"""Map item mod text onto allowlist entries.

Normalization mirrors scripts/resolve_allowlist.py so a mod matches whatever
its case, spacing, or leading plus. An unmatched mod is skipped — the tool
never guesses a stat id, because a wrong id silently skews the search built
from it.
"""

from __future__ import annotations

import re
from dataclasses import replace

from sox.valuation.allowlists import ModEntry
from sox.valuation.rolls import WANTED_LESS
from sox.valuation.tagging import (
    NOT_PLAYER_GEAR,
    minion_subtype,
    subject_for,
    tags_for,
)

_NUMBER = re.compile(r"[+-]?\d+(?:\.\d+)?")

# "Area has patches of Shocked Ground — Unscalable Value". The game tags the
# map mods that nothing a player owns can scale. It is an annotation on the
# line, not part of the mod: the trade stats table carries the text without
# it, so a mod wearing one matched nothing at all.
_ANNOTATION = re.compile(r"\s*[—–-]\s*unscalable value\s*$", re.I)

# Most a pile of weight-1 mods may contribute in total. Community pricing
# guidance is explicit that 4+ low-tier mods make an item worth LESS: they
# occupy affix slots a buyer would otherwise craft into.
SUPPORTING_CAP = 2

# Mods for one buyer before they are worth more together than apart. Measured on
# 10,467 rares against the sum of their mods: two ask 0.91 of it, three 1.04,
# four 1.24 and five or more 1.26.
COHERENCE_FROM = 4
# Ceiling on the coherence bonus so a deep stack cannot dominate the score.
MAX_COHERENCE_BONUS = 3

# Companions ARE minions and share their buyers, so a companion mod counts
# toward both. Universal minion mods count toward every subtype.
MINION_SUBTYPES = ("attack", "caster", "companion")

# The defence family a generic-value mod may still vote inside, and the
# umbrella groups within it that no item is ever said to be FOR — life and
# resistances are bought by every build, so a cluster of them describes no
# buyer. The specific defences stay electable: an ES chest with ES mods is
# an ES item.
DEFENCE_FAMILY = {"defence", "resistance", "life", "es", "armour", "evasion"}
GENERIC_GROUPS = {"defence", "resistance", "life"}
# Value every buyer pays for whatever their build: the defence family, and
# movement speed — the one stat every boots buyer filters on first. Tagged
# "movement" alone it was classed unrelated on ES boots, outlived the junk
# beside it only by weight, and would have gone before the resistances.
GENERIC_VALUE = {"defence", "movement"}
# The weight of a mod an item is bought FOR. Under a defence-family cluster
# it is the only line that names a buyer.
BUILD_DEFINING = 3


def strip_annotation(text: str) -> str:
    """The mod without the game's "Unscalable Value" tag, case intact.

    Needed where the WORDING is the key and not just a normalised form: a
    notable is looked up by name, and "The Soul Meridian — Unscalable Value"
    is not in the table while "The Soul Meridian" is.
    """
    return _ANNOTATION.sub("", text)


def normalize_mod(text: str) -> str:
    text = _NUMBER.sub("#", text)
    text = text.casefold()
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"(?<![a-z0-9])[+-](?=#)", "", text)
    return _ANNOTATION.sub("", text)


def countless(key: str) -> str:
    """One key for a mod however many of the thing it gives.

    The site has one wording, "Has # Charm Slot" or "Loads an additional bolt",
    where the game prints "Has 2 Charm Slots" and "Loads 2 additional bolts".
    """
    return _PLURAL.sub("", _ONE_MORE.sub("# additional", key))


_ONE_MORE = re.compile(r"\ban? additional\b")
_PLURAL = re.compile(r"(?<=[a-z]{2})s\b")


def build_index(entries: list[ModEntry]) -> dict[str, ModEntry]:
    """Normalized text -> entry. A dict, because the allowlist is 400+ mods
    and a linear scan per item mod is needless work. Each is there under its
    countless key too; no two of the site's wordings share one."""
    index = {normalize_mod(e.text): e for e in entries}
    return {countless(key): e for key, e in index.items()} | index


# The trade table carries a stat twice where an item can provide it itself:
# "#% increased Evasion Rating" and "#% increased Evasion Rating (Local)".
# The clipboard shows one wording for both, so the local twin rides on the
# entry and the item's category picks it (stat_ids_for).
LOCAL_SUFFIX = " (Local)"
# What the table adds to tell two stats apart, and no item prints.
_KIND = re.compile(r" \((?:Global|Charm|Flask|Jewel)\)$")


def unlisted_mods(stats: dict, listed: list[ModEntry]) -> list[ModEntry]:
    """A weight-0 entry for every explicit stat the allowlist does not name.

    The allowlist decides WEIGHT — what a mod is worth and which buyer it
    serves. It never decided what could be searched, but it did by default:
    a mod it did not name had no stat id, and the first rung searched an item
    with fewer mods than the one in hand. Glyph Beads, live: "37% increased
    Evasion Rating" and "24% increased Global Armour, Evasion and Energy
    Shield" printed as (unsearchable) on a rare amulet. GGG's own table
    knows every one of them.

    Weight 0 means no score. It is tagged by the same rules as the allowlist
    (sox.valuation.tagging), so it coheres with the weighted mods serving
    its buyer and is widened away by class first, weight second — the hybrid
    defence roll above outlived the rarity roll once it could say it was a
    defence. The rules are the resolver's — explicit ids only (the same
    wording under fractured, crafted or desecrated matches only items
    carrying it that way), every id a wording has (an OR group, never a
    guess), the (Local) twin and the implicit twin alongside.
    """
    known = {normalize_mod(e.text) for e in listed}
    groups = {g.get("id"): g.get("entries") or [] for g in stats.get("result") or []}
    implicit = {e["id"].split(".", 1)[-1]: e["id"] for e in groups.get("implicit", [])}

    wordings: dict[str, tuple[str, list[str]]] = {}
    local: dict[str, str] = {}
    for entry in groups.get("explicit", []):
        # On one line, as the parser has a mod the game prints over several.
        text = " ".join(entry["text"].split())
        # A waystone's or map's mods are difficulty, searched through the
        # tooltip totals and never as floors: "Monster Elemental Resistances
        # ≥ 30" asks for a HARDER stone. The generator refuses these
        # wordings; so does this.
        if NOT_PLAYER_GEAR.search(text):
            continue
        if text.endswith(LOCAL_SUFFIX):
            local[normalize_mod(text[: -len(LOCAL_SUFFIX)])] = entry["id"]
            continue
        text = _KIND.sub("", text)
        wordings.setdefault(normalize_mod(text), (text, []))[1].append(entry["id"])
    # A corruption can give what no affix does, "Immune to Maim" on a jewel.
    # Under the enchant id alone, so nothing else with the words asks for it.
    for entry in groups.get("enchant", []):
        text = " ".join(entry["text"].split())
        key = normalize_mod(text)
        if not (key in wordings or text.endswith(LOCAL_SUFFIX) or "stat_2954116742" in entry["id"]
                or NOT_PLAYER_GEAR.search(text)):
            wordings[key] = (text, [entry["id"]])

    out = []
    for key, (text, ids) in wordings.items():
        if key in known:
            continue
        twins = tuple(implicit[n] for n in (i.split(".", 1)[-1] for i in ids)
                      if n in implicit)
        # Tagged exactly as the allowlist is, so it coheres — and survives
        # widening — like any weighted mod serving the same buyer.
        subject = subject_for(text)
        out.append(ModEntry(
            ids=ids,
            slug=re.sub(r"[^a-z0-9]+", "_", key).strip("_"),
            text=text,
            weight=0,
            category="unlisted",
            tags=tuple(tags_for(text)),
            local_ids=(local[key],) if key in local else (),
            implicit_ids=twins,
            subject=subject,
            minion_subtype=minion_subtype(text, subject),
        ))
    return out + _relic_mods(groups.get("sanctum", []), listed + out)


def _relic_mods(entries: list[dict], others: list[ModEntry]) -> list[ModEntry]:
    """A relic's mods are a table of their own, "Movement Speed" on it another
    stat than on boots. One index holds both, so a wording gear can have too
    keeps its entry and carries the relic's ids beside its own.
    """
    ids: dict[str, tuple[str, list[str]]] = {}
    for entry in entries:
        ids.setdefault(normalize_mod(entry["text"]), (entry["text"], []))[1].append(entry["id"])
    shared = {key: e for e in others if (key := normalize_mod(e.text)) in ids}
    return [
        replace(shared[key], relic_ids=tuple(relic)) if key in shared else
        ModEntry(ids=[], slug=re.sub(r"[^a-z0-9]+", "_", key).strip("_"), text=text,
                 weight=0, category="relic", relic_ids=tuple(relic))
        for key, (text, relic) in ids.items()]


def match_mod(text: str, index: dict[str, ModEntry]) -> ModEntry | None:
    key = normalize_mod(text)
    return index.get(key) or index.get(countless(key))


def match_less(text: str, index: dict[str, ModEntry]) -> ModEntry | None:
    """The entry of the increase that "9% reduced Merchant Prices" is a minus of.

    None for a drawback: one more floor on it would ask for copies as bad.
    """
    if not WANTED_LESS.search(text):
        return None
    entry = match_mod(WANTED_LESS.sub("% increased ", text), index)
    return entry and replace(entry, text=re.sub("(?i)% increased ", "% reduced ", entry.text),
                             weight=0, less=True)


def matched(item_mods: list[str], index: dict[str, ModEntry]) -> list[ModEntry]:
    out = []
    for text in item_mods:
        entry = match_mod(text, index)
        if entry is not None:
            out.append(entry)
    return out


def explain_score(item_mods: list[str], index: dict[str, ModEntry]) -> list[tuple[str, int | None]]:
    """Every mod with the weight it contributed, or None if unrecognised.

    A verdict of junk is only trustworthy if you can see what produced it —
    and an unrecognised mod is as likely to be a gap in the allowlist as a
    worthless roll.
    """
    out: list[tuple[str, int | None]] = []
    supporting = 0
    for text in item_mods:
        entry = match_mod(text, index)
        if entry is None:
            out.append((text, None))
            continue
        weight = entry.weight
        if weight == 1:
            if supporting >= SUPPORTING_CAP:
                out.append((text, 0))  # capped: contributed nothing
                continue
            supporting += weight
        out.append((text, weight))
    return out


def score_mods(item_mods: list[str], index: dict[str, ModEntry]) -> tuple[int, dict[str, int]]:
    total = 0
    supporting = 0
    by_category: dict[str, int] = {}
    for entry in matched(item_mods, index):
        weight = entry.weight
        if not weight:
            continue  # unlisted: searchable, never scored
        if weight == 1:
            if supporting >= SUPPORTING_CAP:
                continue
            supporting += weight
        total += weight
        by_category[entry.category] = by_category.get(entry.category, 0) + weight
    return total, by_category


def coherence_keys(entry: ModEntry) -> tuple[str, ...]:
    """The buyer groups a mod belongs to.

    Minion buyers are not interchangeable: universal minion mods serve every
    minion build, while subtype mods (attack / caster / companion) serve only
    theirs. Companions are minions, so they count toward both.
    """
    if entry.subject in ("minion", "companion"):
        if entry.minion_subtype:
            return (f"minion:{entry.minion_subtype}",)
        return ("minion", *(f"minion:{s}" for s in MINION_SUBTYPES))
    if entry.subject == "totem":
        return ("totem",)
    return tuple(entry.tags)


def dominant_archetype(
    entries: list[ModEntry], seed: dict[str, int] | None = None
) -> tuple[str | None, int]:
    """The buyer group the most mods on this item serve.

    A group of one is not a cluster. With every archetype at a count of one
    the winner is whichever happened to be seen first, and ordering the query
    by it put an incidental mana roll ahead of the item's best mod.

    Counts tie constantly — a hybrid weapon carrying two elemental mods and
    two physical ones is 2-2 — and taking the first was the same coin flip in
    a different place. The heavier group wins: two build-defining mods
    describe a buyer better than one build-defining and one supporting. If the
    weights tie too the item genuinely serves both, and claiming either is
    worse than admitting there is no cluster.
    """
    # The item's own defence type votes: an ES chest is an ES item before any
    # mod is read.
    counts: dict[str, int] = dict(seed or {})
    weights: dict[str, int] = {}
    for entry in entries:
        keys = coherence_keys(entry)
        # Generic value cannot say who the buyer IS. A resistance mod's
        # "elemental" tag let three res rolls crown an elemental buyer on a
        # minion ring, and widening then dropped the minion mod the market
        # prices the ring on. A defence-tagged mod votes only within the
        # defence family — its specific defence (es, armour, evasion) can
        # still cluster with the base it serves.
        if "defence" in keys:
            keys = tuple(k for k in keys if k in DEFENCE_FAMILY)
        for key in keys:
            counts[key] = counts.get(key, 0) + 1
            weights[key] = weights.get(key, 0) + entry.weight
    # The umbrella groups every build pays into are not electable, same
    # reasoning as defence_seed never seeding "defence": the catch-all would
    # outvote the specific archetype on any well-rolled item.
    for generic in GENERIC_GROUPS:
        counts.pop(generic, None)
    if not counts:
        return None, 0
    # Shortest key first among equals, so a tie inside one family is reported
    # as the family — "minion", not "minion:attack".
    ranked = sorted(counts.items(),
                    key=lambda kv: (-kv[1], -weights.get(kv[0], 0), len(kv[0])))
    key, top = ranked[0]
    if top < 2:
        return None, top
    # Only a DIFFERENT family can make an item ambiguous. A universal minion
    # mod votes for "minion" and for every subtype of it at once, so the
    # runner-up is routinely the same mods under another name — and the tie
    # rule read that as two buyers and gave up. A ring carrying minion damage,
    # minion crit and minion attack speed reported "none — the mods serve
    # different builds", scored no coherence at all, and then had its query
    # ranked by weight alone, which is how a search describes a buyer who does
    # not exist.
    rival = next(((k, c) for k, c in ranked[1:]
                  if k.split(":", 1)[0] != key.split(":", 1)[0]), None)
    if rival is not None:
        runner, second = rival
        if second == top and weights.get(runner, 0) == weights.get(key, 0):
            return None, top
    return key, top


def survival_class(entry: ModEntry, dominant: str | None) -> int:
    """How long a mod deserves to survive widening, smaller = longer.

    0 — serves the dominant archetype: what the item's buyer filters on.
    1 — generic value: defence-tagged mods (life, resistances) and movement
        speed, which every buyer pays for whatever their build.
    2 — unrelated: serves some OTHER buyer — an attack mod on a minion ring
        constrains the comparables while describing nobody who would buy it,
        so it is the first thing widening gives up.

    With no dominant archetype there is nobody to be unrelated to, and rank
    alone decides.

    A defence family (es, armour, evasion) names what the item IS, not who
    buys it. Armageddon Charm, live: two unlisted ES rolls — weight 0 —
    elected "es" on an amulet, the +3 minion skills became unrelated and
    was the first thing widened away, and the two ES rolls were the last
    standing. Under a defence cluster a build-defining mod is the only line
    that names a buyer, so it leads; the defence rolls are the generic value
    every buyer pays for; and the rest is unrelated as ever.
    """
    if dominant is None:
        return 0
    keys = set(coherence_keys(entry))
    if dominant in DEFENCE_FAMILY:
        # Generic value is not a buyer either: movement speed is weight 3
        # and every boots buyer pays for it.
        generic = (GENERIC_VALUE | DEFENCE_FAMILY) & keys
        if entry.weight >= BUILD_DEFINING and not generic:
            return 0
        return 1 if generic else 2
    if dominant in keys:
        return 0
    return 1 if GENERIC_VALUE & keys else 2


def select_synergistic(
    entries: list[ModEntry],
    limit: int,
    tiers: dict[str, int] | None = None,
    texts: dict[int, str] | None = None,
    rolls: dict[str, tuple[float, float, float]] | None = None,
    seed: dict[str, int] | None = None,
    desecrated: set[str] | None = None,
    judge: list[ModEntry] | None = None,
) -> tuple[list[ModEntry], str]:
    """Order the mods for the query: cohering, then generic, then unrelated.

    `judge` is every mod the archetype is read from — the whole item — when
    `entries` is only what is left to order. The mods riding an equipment
    filter and the ones summed into a pseudo total are not stat filters,
    but they are what names the buyer: Rage Dash, live, was ES boots whose
    two ES mods rode the filter and whose resistances rode a total, so the
    order was judged from movement speed and a shock-duration roll alone,
    found no cluster, and ranked the junk roll as if the buyer filtered on
    it. Rung 3 kept it and dropped the 80% of resistance.

    Every allowlisted mod belongs in the search — a chaos resistance roll adds
    value whether or not it serves the item's main archetype. Coherence
    decides the ORDER, not membership, so when the ladder widens the mods that
    serve one buyer are the ones that survive — and a mod serving a DIFFERENT
    buyer goes behind the generic value everyone pays for.

    Within each class a desecrated mod leads whatever the weights say — it
    was bone-crafted onto the item on purpose, the strongest buyer signal
    the item carries (a minion ring's desecrated minion mod is what its
    5-49 div comparables share, while the weight table preferred the fire
    roll beside it). Then weight, then roll quality, and tier breaks ties.
    """
    if not entries:
        return [], ""

    key, _ = dominant_archetype(entries if judge is None else judge, seed=seed)

    def rank(entry: ModEntry) -> tuple[int, int, float, int]:
        text = (texts or {}).get(id(entry))
        tier = (tiers or {}).get(text or "", 99)
        # Roll quality decides between mods of equal tier. A weak roll is the
        # first thing a buyer stops filtering on: "Adds 6 to 102 Lightning"
        # sits near the floor of its range and says little about the item,
        # while a near-max roll is what makes it worth listing.
        percentile = 0.5
        span = (rolls or {}).get(text or "")
        if span:
            actual, low, high = span
            if high > low:
                percentile = min(max((actual - low) / (high - low), 0.0), 1.0)
        # Weight leads: a build-defining mod belongs in the query whatever it
        # rolled. Roll quality then separates mods of equal weight — "Adds 6
        # to 102 Lightning" at the floor of its range says less about the item
        # than a strong roll of the same weight — and tier breaks what is left.
        chosen = 1 if text in (desecrated or set()) else 0
        return (-chosen, -entry.weight, -percentile, tier)

    ordered = sorted(entries, key=lambda e: (survival_class(e, key), *rank(e)))
    return ordered[:limit], key or ""


def coherence_bonus(
    item_mods: list[str], index: dict[str, ModEntry],
    seed: dict[str, int] | None = None,
) -> tuple[int, str]:
    """Reward many mods serving ONE archetype.

    Counted over archetype tags and subjects, not allowlist categories: a real
    build's mods span categories (projectile levels + attack speed + flat
    damage is a bow item), while one category can hold mods for two unrelated
    builds (+Melee Skills and +Spell Skills share no buyer).
    """
    entries = matched(item_mods, index)
    key, top = dominant_archetype(entries, seed=seed)
    if key is None:
        return 0, ""
    bonus = min(max(top - COHERENCE_FROM + 1, 0), MAX_COHERENCE_BONUS)
    return bonus, (f"{key}x{top}" if bonus else "")
