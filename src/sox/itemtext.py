"""Parse the item text PoE2 puts on the clipboard with Ctrl+C.

There is no PoE2 stash API, so this is how items get in. The format is
section-based, sections separated by a line of dashes:

    Item Class: Bows
    Rarity: Rare
    Oblivion Strike          <- rare/unique carry a name AND a base line
    Rider Bow
    --------
    Physical Damage: 36-61
    Critical Hit Chance: 5.00%
    --------
    Requires: Level 51, 103 (augmented) Dex
    --------
    Item Level: 80
    --------
    { Prefix Modifier "Shocking" (Tier: 4) - Damage, Elemental, Lightning, Attack }
    Adds 5(1-5) to 82(62-89) Lightning Damage

With "Advanced Item Descriptions" enabled the game also emits the modifier
header shown above and inlines each roll as `actual(min-max)`. That is a
gift: it gives the tier and the roll range without a lookup, so rares can be
roll-scored the same way uniques are.

The output dict deliberately mirrors the trade API's item shape so that
everything downstream (classify, index pricing, candidate scoring) works
unchanged whether an item came from the clipboard or from a trade fetch.
"""

from __future__ import annotations

import re
from functools import lru_cache

SEPARATOR = re.compile(r"^-{3,}$")

# "{ Prefix Modifier "Shocking" (Tier: 4) - Damage, Elemental, Attack }"
# "{ Unique Modifier - Defences }"
# "{ Desecrated Suffix Modifier "of Amanamu" (Tier: 1) - ... }"  <- TWO words
# before "Modifier", so the kind must not be a single \w+.
# "Enhancement" as well as "Modifier": a Corruption Enhancement heads its
# block as "{ Corruption Enhancement — Damage }", with no "Modifier" anywhere,
# so the header went unrecognised and its stat line fell through as an
# ordinary explicit mod.
#
# The kind is OPTIONAL, because an enhancement can head its block with nothing
# else at all: "{ Enhancement }" over an "Allocates The Soul Meridian" line.
# Requiring a word before it left the brace line itself parsed as a modifier,
# printed as one in the score breakdown, and counted as an affix the item does
# not actually spend.
MOD_HEADER = re.compile(
    r"^\{\s*(?:(?P<kind>\w+)(?:\s+\w+)*?\s+)?(?P<block>Modifier|Enhancement)"
    r'(?:\s+"(?P<name>[^"]*)")?'
    r"(?:\s*\(Tier:\s*(?P<tier>\d+)\))?"
    r".*\}$"
)

# "5(1-5)" -> actual 5, range (1, 5).  Also "+57(41-60)", "56(50-70)%"
ROLL = re.compile(r"(-?\d+(?:\.\d+)?)\((-?\d+(?:\.\d+)?)-(-?\d+(?:\.\d+)?)\)")

# A stat line can carry its own marker, which OVERRIDES the section header:
#   "36% increased Physical Damage (rune)"
#   "Adds 32 to 59 Physical Damage (fractured)"  <- inside a Prefix Modifier block
MOD_MARKER = re.compile(r"\s*\((implicit|fractured|rune|desecrated|enchant|crafted|scourge)\)\s*$", re.I)

# An unrevealed desecrated modifier occupies an affix slot but its stat is
# not yet known, so it is worth nothing until revealed. The whole line IS the
# marker. The exact literal could not be confirmed from GGG data, so a pattern
# family is matched rather than one guessed string: PoE2 wording is
# "Unrevealed Prefix/Suffix Modifier" (cf. the pseudo stats "# Unrevealed
# Prefix Modifiers"), and PoE1 used "Veiled".
UNREVEALED = re.compile(r"^(?:unrevealed|veiled)\b.*modifier\b", re.I)

# A tablet's second implicit line, "10 uses remaining". Not a mod: it is how
# much of the tablet is left.
USES_LEFT = re.compile(r"^(\d+) uses? remaining$", re.I)

# Uncut gems put the level in the name: "Uncut Skill Gem (Level 19)".
GEM_LEVEL = re.compile(r"\(Level\s+(\d+)\)")

# frameType values the trade API uses; kept so downstream code sees one shape.
FRAME_BY_RARITY = {
    "normal": 0, "magic": 1, "rare": 2, "unique": 3,
    "gem": 4, "currency": 5,
}

# Header lines that are flags rather than key/value properties.
FLAGS = {
    "corrupted": "corrupted",
    "twice corrupted": "twiceCorrupted",
    "sanctified": "sanctified",
    "mirrored": "mirrored",
    "unidentified": "unidentified",
    "split": "split",
}

UNIDENTIFIED_TIER = re.compile(r"(?<=^unidentified)\s*\(tier (\d+)\)$")

# A twice-corrupted item prints only "Twice Corrupted" — never "Corrupted" as
# well — so the plain flag has to be implied or the item reads as untouched.
IMPLIES = {"twiceCorrupted": "corrupted"}

# Section keys that are not item properties.
_SKIP_PROPERTY_KEYS = {"requires", "item level", "stack size", "note"}


def _split_sections(text: str) -> list[list[str]]:
    sections: list[list[str]] = [[]]
    for line in text.splitlines():
        line = line.rstrip()
        if SEPARATOR.match(line.strip()):
            sections.append([])
        elif line.strip():
            sections[-1].append(line)
    return [s for s in sections if s]


# "Requires: Level 78, 163 (unmet) Dex" on one line, or a "Requirements:"
# header with "Level: 78" / "Dex: 67" beneath it. Both appear.
_PARENTHETICAL = re.compile(r"\s*\([^)]*\)")
_REQ_LEVEL = re.compile(r"\blevel:?\s*(\d+)", re.I)
_REQ_ATTR_SUFFIX = re.compile(r"(\d+)\s+(str|dex|int)\b", re.I)
_REQ_ATTR_PREFIX = re.compile(r"\b(str|dex|int):\s*(\d+)", re.I)


def parse_requirements(section: list[str]) -> dict[str, int]:
    """What the item demands of its wearer, as trade's req_filter keys."""
    joined = _PARENTHETICAL.sub("", " ".join(section))
    out: dict[str, int] = {}
    level = _REQ_LEVEL.search(joined)
    if level:
        out["lvl"] = int(level.group(1))
    for value, attr in _REQ_ATTR_SUFFIX.findall(joined):
        out[attr.lower()] = int(value)
    for attr, value in _REQ_ATTR_PREFIX.findall(joined):
        out[attr.lower()] = int(value)
    return out


def _strip_augmented(value: str) -> str:
    return re.sub(r"\s*\((?:augmented|unmet)\)", "", value).strip()


def split_marker(line: str) -> tuple[str, str | None]:
    """Return (line without its marker, marker) — e.g. "(fractured)"."""
    match = MOD_MARKER.search(line)
    if not match:
        return line.strip(), None
    return MOD_MARKER.sub("", line).strip(), match.group(1).lower()


def gem_level(name: str) -> int | None:
    match = GEM_LEVEL.search(name or "")
    return int(match.group(1)) if match else None


def strip_rolls(text: str) -> str:
    """Turn "Adds 5(1-5) to 82(62-89) Lightning Damage" into the plain line.

    The allowlist matches on plain mod text, so advanced descriptions must be
    reduced to what the game shows without them.
    """
    return ROLL.sub(r"\1", text).strip()


def parse_rolls(text: str) -> list[tuple[float, float, float]]:
    """Every (actual, min, max) triple in an advanced mod line.

    A negative roll prints its range UNSIGNED — "-30(30-30)% to all
    Elemental Resistances" — with the sign on the roll and nowhere else.
    Read at face value the floor sat above the roll, and the pseudo total
    then asked a Rondel of Fragility for 90 resistance it exists to lose:
    that filter led every rung, so each returned nothing and the amulet was
    priced on its name alone. The sign is the roll's, so it is the range's.
    """
    out = []
    for a, lo, hi in ROLL.findall(text):
        actual, lo, hi = float(a), float(lo), float(hi)
        if actual < 0 and lo >= 0 and hi >= 0:
            lo, hi = -hi, -lo
        out.append((actual, lo, hi))
    return out


def parse(text: str) -> dict:
    """Parse clipboard item text into a trade-API-shaped item dict."""
    sections = _split_sections(text)
    if not sections:
        raise ValueError("empty item text")

    item: dict = {
        "itemClass": None,
        "rarity": None,
        "name": None,
        "typeLine": None,
        "baseType": None,
        "identified": True,
        "requirements": {},
        "corrupted": False,
        "twiceCorrupted": False,
        "sanctified": False,
        "mirrored": False,
        "properties": [],
        "implicitMods": [],
        "explicitMods": [],
        "fracturedMods": [],
        "runeMods": [],
        "desecratedMods": [],
        "enchantMods": [],
        "unrevealedMods": [],
        # The explicit mods the game marks "(crafted)", listed a second time:
        # they are searched as explicits, and worth more than one.
        "craftedMods": [],
        "modTiers": {},
        "modRanges": {},
    }

    header = sections[0]
    rest = sections[1:]

    name_lines: list[str] = []
    for line in header:
        if line.startswith("Item Class:"):
            item["itemClass"] = line.split(":", 1)[1].strip()
        elif line.startswith("Rarity:"):
            item["rarity"] = line.split(":", 1)[1].strip()
        else:
            name_lines.append(line.strip())

    # Rare and unique items print a name line then a base line. Normal and
    # magic print one line, which IS the base (magic wraps it in affixes).
    if len(name_lines) >= 2:
        item["name"] = name_lines[0]
        item["baseType"] = name_lines[1]
        item["typeLine"] = name_lines[1]
    elif name_lines:
        item["baseType"] = name_lines[0]
        item["typeLine"] = name_lines[0]

    rarity = (item["rarity"] or "").lower()
    item["frameType"] = FRAME_BY_RARITY.get(rarity, 0)

    # Uncut gems name their level, and the index keys on exactly that string.
    level = gem_level(item["baseType"] or "")
    if level is not None:
        item["gemLevel"] = level

    for section in rest:
        uses = [m for line in section if (m := USES_LEFT.match(split_marker(line)[0]))]
        if uses:
            item["usesLeft"] = int(uses[0].group(1))
            section = [line for line in section
                       if not USES_LEFT.match(split_marker(line)[0])]
        if section:
            _parse_section(section, item)

    return item


def _flag(line: str) -> str | None:
    """The key into FLAGS, or None. A drop can say its tier behind the flag,
    "Unidentified (Tier 4)", which read as a mod of that name."""
    key = UNIDENTIFIED_TIER.sub("", line.strip().lower())
    return key if key in FLAGS else None


# "Require 2 additional enemies to be Surrounded" is a mod, and so is "Left ring
# slot: Projectiles from Spells Fork", colon and all.
REQUIREMENTS = re.compile(r"^Require(?:s|ments)\b")
RING_SLOT = re.compile(r"^(?:Left|Right) ring slot: ", re.I)


def _parse_section(section: list[str], item: dict) -> None:
    from sox.modlines import rejoin

    section, rejoined = rejoin(section)
    joined = " ".join(section).lower()

    # Flag-only sections such as a lone "Corrupted".
    for line in section:
        key = _flag(line)
        if key:
            if key == "unidentified":
                item["identified"] = False
                tier = UNIDENTIFIED_TIER.search(line.strip().lower())
                if tier:
                    item["unidentifiedTier"] = int(tier.group(1))
            else:
                item[FLAGS[key]] = True
                implied = IMPLIES.get(FLAGS[key])
                if implied:
                    item[implied] = True

    if section[0].startswith("Item Level:"):
        item["ilvl"] = int(re.sub(r"\D", "", section[0]) or 0)
        return
    if section[0].startswith("Stack Size:"):
        raw = section[0].split(":", 1)[1].split("/")[0]
        item["stackSize"] = int(re.sub(r"\D", "", raw) or 1)
        return
    # "Requires:" on one line, or a "Requirements:" header with the values
    # beneath it. Matching only the first spelling let the second fall through
    # and land "Level: 78" in the property list.
    if REQUIREMENTS.match(section[0]) and section[0] not in rejoined:
        item["requirements"] = parse_requirements(section)
        return
    note = NOTE_LINE.match(section[0].strip())
    if note:
        # Keep it: it is the seller's own asking price, worth reporting.
        item["note"] = note.group(1).strip()
        return
    if ("modifier" in joined or "enhancement" in joined) and "{" in joined:
        _parse_mod_section(section, item)
        return
    if any(_flag(line) for line in section):
        return

    # Property section, e.g. "Energy Shield: 44 (augmented)".
    #
    # A property can share a section with real mods: a unique that grants a
    # skill prints "Grants Skill: Level 20 Spirit Vessel" at the head of its
    # explicit block. Lines that are not properties fall through to the mod
    # pass below, because treating the whole section as properties on the
    # strength of one colon dropped every mod under it.
    matched_property = False
    leftover = []
    for line in section:
        if ":" not in line or line in rejoined or RING_SLOT.match(line):
            leftover.append(line)
            continue
        key, value = line.split(":", 1)
        key, value = key.strip(), _strip_augmented(value)
        if key.lower() in _SKIP_PROPERTY_KEYS or not value:
            continue
        item["properties"].append({"name": key, "values": [[value, 0]]})
        matched_property = True

    # A charm's or a flask's own numbers are sentences without a colon: "Lasts
    # 3.40 Seconds", "Consumes 20 of 60 Charges on use", and what it does. Read
    # as mods they were five red "unsearchable" rows on every charm.
    if any(CHARGES_LINE.match(line) for line in section):
        return

    # A section with no colons and no modifier header is either an implicit
    # (when advanced descriptions are off) or unique flavour text. Only lines
    # that look like a stat are kept.
    for line in (leftover if matched_property else section):
            stripped, marker = split_marker(line)
            # Checked BEFORE _looks_like_mod: "Unrevealed Suffix Modifier"
            # carries no number, so the mod-shape filter would drop it and the
            # affix slot it occupies would look free.
            if UNREVEALED.match(stripped):
                item["unrevealedMods"].append(stripped)
                continue
            if line not in rejoined and not _looks_like_mod(line):
                continue
            field = _KIND_TO_FIELD.get(marker or "", "explicitMods")
            plain = strip_rolls(stripped)
            item[field].append(plain)
            if marker == "crafted":
                item["craftedMods"].append(plain)
            # Advanced descriptions inline the roll range here too, not only
            # inside a "{ ... Modifier }" block. Missing them left desecrated
            # and rune mods with no roll quality, which decides both the roll
            # score and which mods a search keeps.
            rolls = parse_rolls(stripped)
            if rolls:
                actual, lo, hi = max(rolls, key=lambda r: r[2] - r[1])
                item["modRanges"][plain] = (actual, lo, hi)


# A copied trade listing carries the seller's asking price as a note. It is
# not a modifier and must not be scored as one.
NOTE_LINE = re.compile(r"^Note:\s*(.*)$", re.I)
# A microtransaction applied to the item: "Has Skysliver Skin. You can
# reclaim this by shift-clicking this item." The reclaim sentence is the
# tell; the verb rule below would take "Has" for a stat.
COSMETIC_LINE = re.compile(r"reclaim this by shift-clicking", re.I)


# Only the block of a flask's or a charm's own numbers carries this line.
CHARGES_LINE = re.compile(r"^Currently has \d+ Charges?$", re.I)


def _looks_like_mod(line: str) -> bool:
    """A stat line carries a number, the game's own kind marker, a known stat
    verb, or a value-less wording GGG's table lists; flavour text carries
    none of these."""
    if NOTE_LINE.match(line.strip()) or COSMETIC_LINE.search(line):
        return False
    if any(ch.isdigit() for ch in line):
        return True
    stripped, marker = split_marker(line)
    # "(implicit)", "(rune)": the game's own word that the line is a stat,
    # whatever it says. Rage Dash, live: "Your speed is Unaffected by Slows
    # while Sprinting (implicit)" had no number and none of the verbs below,
    # so the corrupted boots went to market with the implicit on neither the
    # searched list nor the unsearched one.
    if marker:
        return True
    # The waystone mods with no number: "Players are periodically Cursed with
    # Elemental Weakness", "Monsters are Armoured", "Monsters are Evasive".
    if re.search(r"\b(cannot|immune|gain|grants|has|have|cursed|armoured|evasive)\b",
                 line, re.I):
        return True
    # Every other value-less wording the stats table lists. Without advanced
    # descriptions a suffix has no header and no marker, and a bare "Your
    # speed is unaffected by Slows" is a mod, not a line of flavour.
    return _fold(stripped) in _flag_wordings()


def _fold(text: str) -> str:
    return " ".join(text.split()).casefold()


@lru_cache(maxsize=1)
def _flag_wordings() -> frozenset[str]:
    """Every value-less mod text GGG's table knows, in any group."""
    from sox.valuation.allowlists import load_flags

    return frozenset(_fold(text) for group in load_flags().values() for text in group)


_KIND_TO_FIELD = {
    "prefix": "explicitMods",
    "suffix": "explicitMods",
    "explicit": "explicitMods",
    "implicit": "implicitMods",
    "unique": "explicitMods",
    "fractured": "fracturedMods",
    "rune": "runeMods",
    "desecrated": "desecratedMods",
    "enchant": "enchantMods",
    # A Corruption Enhancement is not an affix — it occupies no prefix or
    # suffix slot — and the trade API files it under the enchant group, the
    # same place the notables turned out to live.
    "corruption": "enchantMods",
    # A bare "{ Enhancement }" for the same reason: no kind, no affix slot,
    # and the enchant group is where the trade API keeps it.
    "enhancement": "enchantMods",
    "crafted": "explicitMods",
}


def _parse_mod_section(section: list[str], item: dict) -> None:
    """Advanced descriptions: a header line then one or more stat lines."""
    field = "explicitMods"
    tier: int | None = None

    for line in section:
        header = MOD_HEADER.match(line.strip())
        if header:
            kind = (header.group("kind") or header.group("block")).lower()
            field = _KIND_TO_FIELD.get(kind, "explicitMods")
            tier = int(header.group("tier")) if header.group("tier") else None
            continue

        stripped, marker = split_marker(line)
        if UNREVEALED.match(stripped):
            # Occupies an affix slot, contributes nothing knowable.
            item["unrevealedMods"].append(stripped)
            continue
        plain = strip_rolls(stripped)
        if not plain:
            continue
        # A per-line marker wins over the block header: a fractured mod can
        # appear inside a Prefix Modifier block and is still fractured.
        target = _KIND_TO_FIELD.get(marker, field) if marker else field
        item[target].append(plain)
        if marker == "crafted":
            item["craftedMods"].append(plain)
        if tier is not None:
            item["modTiers"][plain] = tier
        rolls = parse_rolls(line)
        if rolls:
            # Store the widest span on the line; that is what roll scoring uses.
            actual, lo, hi = max(rolls, key=lambda r: r[2] - r[1])
            item["modRanges"][plain] = (actual, lo, hi)
