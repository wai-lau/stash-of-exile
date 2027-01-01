"""Build a trade2 query.

The search is NOT "find my item". It is "find the cheapest item at least as
good as mine", so every constraint is a minimum and there are no maximums —
each mod's minimum sitting at the floor of its roll's own range, because a
roll one point under ours is the same good at the same tier. Every listing
returned is therefore at least our item's tier on every constrained axis,
which makes the cheapest one a CEILING on our ask rather than a comparable
sale.
"""

from __future__ import annotations

import hashlib
import json

from sox.valuation import unidentified
from sox.valuation.allowlists import ModEntry
from sox.valuation.categories import base_type, category_for
from sox.valuation.classify import ItemClass, Rarity, classify, rarity_of
from sox.valuation.equipment import defence_mod_texts, equipment_floors
from sox.valuation.ladder import rank
from sox.valuation.mods import countless, normalize_mod
from sox.valuation.properties import QUALITY_BASELINE, property_number, quality_percent
from sox.valuation.rolls import REDUCED
from sox.valuation.stat_filters import granted_skill_filter, granted_skill_text, searchable_mods
from sox.valuation.tablets import is_tablet, uses_filter, uses_text
from sox.valuation.waystones import waystone_filters

# Widening ladder: how many cohering stats to keep at each rung.
#
# Minimums are NEVER lowered below the roll's own tier. Searching under the
# tier asks "what are worse items worth", which answers a different question
# and drags the price down. Widening instead drops the weakest mod — by the
# game's own tier where the item reports one — so every rung still describes
# an item of at least your item's tiers on the stats that remain.
#
# The last rung keeps NO mods. What is left is still a real search — category,
# rarity, item level, requirements, and the totals in the equipment filters —
# and on a weapon those totals are most of the item: a mace priced on DPS and
# requirements alone is exactly how you would search for one by hand. Without
# this rung a weapon whose exact mods nobody else rolled came back unpriced
# while comparable maces were listed at 10 divine.
#
# No item carries this many searchable stats, so the first rung's cap is never
# reached: it asks for the WHOLE item.
ALL_STATS = 99

# The ladder starts from the whole item and only then begins trimming. The
# first search is the only one that describes the item exactly, and when it
# does return a firm sample it is the truest ceiling there is — a five-mod
# rare priced on its best four was priced as a different, lesser item while
# the real one was listed. Starting wide costs nothing when it is too narrow:
# a rung with too few matches is kept as a fallback and the ladder widens, so
# the exact search is at worst one extra API call and at best the answer.
RELAX_STEPS = (ALL_STATS, 4, 3, 2, 1, 0)

# The most a search may ask for without a login, in `complexity`. The site began
# to refuse more on 2026-12-30: "Query is too complex".
COMPLEXITY_LIMIT = 15


def _group_cost(group: dict) -> int:
    """A count group costs two on top of its filters, an `and` nothing."""
    return len(group["filters"]) + (2 if group.get("type", "and") != "and" else 0)


def complexity(query: dict) -> int:
    """What the site counts a search as, measured on 2026-12-30.

    One for each filter, one more for each group of them, two more for a count
    group, and one each for a name and a base. The price is counted without a
    group of its own.
    """
    body = query["query"]
    cost = sum(name in body for name in ("name", "type"))
    for name, group in body["filters"].items():
        cost += len(group["filters"]) + (name != "trade_filters")
    return cost + sum(_group_cost(group) for group in body["stats"])


def _affordable(rows: list, room: int) -> list:
    """The strongest rows that fit in `room`: the weakest are given up first,
    as in widening."""
    kept = []
    for row in rows:
        room -= _group_cost(row[0]) if "type" in row[0] else 1
        if room < 0:
            break
        kept.append(row)
    return kept


TRIAL_KEYS = ("map.barya", "map.ultimatum")


def _scope(item: dict, category: str) -> tuple[dict, dict, dict]:
    """(type filters, requirement caps, misc filters): what kind of item it is."""
    type_filters: dict = {"category": {"option": category}}
    rarity = rarity_of(item)
    if classify(item) is ItemClass.UNIQUE:
        # A unique is identified by name; its base alone would match rares.
        type_filters["rarity"] = {"option": "unique"}
    elif rarity is not None:
        # The rarity itself, not "nonunique", which spans all three at once.
        # A rare, a magic and a normal of the same base are different goods:
        # the normal is bought as a craft base and priced on its ilvl, the
        # magic on its two mods and the room to regal it, the rare on its
        # mods. Lumping them together priced each against the others' market.
        type_filters["rarity"] = {"option": rarity.value}

    # Item level constrains a CRAFT BASE and nothing else. A normal or magic
    # item is bought for the tiers its level can roll, so the level is the
    # good itself — and a floor, not a pin: a higher level rolls everything
    # a lower one can and more. Pinned exactly, a Bloodstone Amulet with
    # Spirit and +1 minion skills found nothing at four rungs while every
    # ilvl-40 copy was at least as good. A rare is bought on the mods it
    # already rolled and a unique on its roll; there the level excludes
    # comparables while describing nothing a buyer shops for.
    ilvl = int(item.get("ilvl") or 0)
    if ilvl and rarity in (Rarity.NORMAL, Rarity.MAGIC):
        type_filters["ilvl"] = {"min": ilvl}

    # Quality on a gem is part of what is being bought, at any value. On
    # everything else a whetstone takes a listing to 20%, so up to the
    # baseline the cheaper copy is still a comparable — but ABOVE it the
    # quality cannot be bought, and the equipment filters file every defence
    # normalised to 20% (QUALITY_BASELINE), so without this floor the extra
    # quality — the whole of what an "Exceptional" prefix marks — is priced
    # at exactly nothing.
    is_gem = classify(item) is ItemClass.GEM
    if is_gem:
        quality = property_number(item, "Quality")
        if quality:
            type_filters["quality"] = {"min": quality}
    elif (quality := quality_percent(item)) > QUALITY_BASELINE:
        type_filters["quality"] = {"min": quality}

    # A gem is one good at one level, and the level is what separates the
    # copies. A floor, like everything else: a higher-level copy is at least
    # as good. The misc group also carries the corruption pin, below.
    misc: dict = {}
    if is_gem:
        level = property_number(item, "Level")
        if level:
            misc["gem_level"] = {"min": level}

    # A trial key opens a trial at its area level, which is all that tells two
    # of them apart: without it a level 80 was held against the level 45s.
    if category in TRIAL_KEYS and (area := property_number(item, "Area Level")):
        misc["area_level"] = {"min": area}

    # Requirements are a COST, not a benefit, so they take a max where every
    # other filter takes a min. An item demanding less than ours is strictly
    # easier to equip and is a comparable; one demanding more is not, and it
    # is also what separates a Bandit Mace from the whole one-handed category.
    # Never the LEVEL, though: it follows the mods rather than the base — a
    # Bloodstone Amulet with Spirit and +1 minion skills was searched at
    # "level ≤ 36" and found nothing at four rungs — and a level the buyer
    # is past is not a cost anyone pays.
    #
    # Nor on a GEM at all: its requirements follow its level, so a cap would
    # only exclude the higher-level copies the level floor lets in. Nor on a
    # unique searched by its name: every copy has the same, and the cap would
    # take the room of a mod (COMPLEXITY_LIMIT).
    named = rarity is Rarity.UNIQUE and item.get("name")
    requirements = {} if is_gem or named else {
        key: {"max": value}
        for key, value in (item.get("requirements") or {}).items()
        if key != "lvl"
    }

    # A corrupted or sanctified listing is not "at least as good" as an
    # untouched copy — corruption closes off every further craft, and a
    # sanctified copy carries a bonus ours does not. Leaving them in the
    # results lets one drag the cheapest match below our item's real floor.
    #
    # Pinned only when ours is neither. Once the item has been touched at all
    # the whole market is comparable again, so both stay unconstrained rather
    # than pinning the one flag we happen not to carry.
    # Twice corrupted is deliberately NOT pinned. It reads as scarcer, and the
    # narrowed search does return dearer listings, but a second corruption is
    # as likely to have ruined the item as improved it — the dearer listings
    # are ones that survived it, not proof that ours did.
    if not item.get("corrupted") and not item.get("sanctified"):
        misc["corrupted"] = {"option": "false"}
        misc["sanctified"] = {"option": "false"}
    return type_filters, requirements, misc


def _bought_as_base(item: dict) -> bool:
    """Whether the base is part of what is asked for, whatever the mods.

    A rare is bought on the mods it rolled, except a tablet: the base is what it
    adds to the map, and a rare Abyss asks ten times a rare Irradiated.
    A Time-Lost jewel is another: widened to one mod, a Ruby met 4,722 jewels
    of every colour from 1 exalted, and 57 Rubies from 10.
    """
    timelost = (base_type(item) or "").startswith("Time-Lost ")
    trial_key = category_for(item) in TRIAL_KEYS
    return is_tablet(item) or timelost or trial_key or rarity_of(item) in (
        Rarity.NORMAL, Rarity.MAGIC, Rarity.UNIQUE)


def _pin(item: dict) -> list[str]:
    """The market the search is scoped to, as the report's first line."""
    # The market the search is scoped to leads: the rarity always pins, and
    # the name and base pin for the rarities bought as one thing. A unique
    # searched by name printed nothing that said so, and 603 Oaksworn
    # listings read as an anonymous shield market.
    pin = []
    if item.get("name") and rarity_of(item) is Rarity.UNIQUE:
        pin.append(item["name"])
    if classify(item) is ItemClass.UNIQUE:
        pin.append("unique")
    elif rarity_of(item) is not None:
        pin.append(rarity_of(item).value)
    if _bought_as_base(item):
        base = base_type(item)
        if base:
            pin.append(base)
    return [" · ".join(pin)] if pin else []


def _build(
    item: dict,
    category: str,
    index: dict[str, ModEntry],
    notables: dict[str, tuple[str, ...]],
    status: str = "any",
    relax: int = 0,
    only: tuple[str, ...] | None = None,
    limit: int | None = None,
) -> tuple[dict, str, list[str], list[str]]:
    """The query, the buyer group behind it, the stats it asks for, and its
    lines for the report.

    One function, because the report is evidence about the price and the two
    used to be derived separately from the same item.
    """
    if unidentified.is_unidentified(item):
        query, shown = unidentified.build(item, category, status, relax)
        return query, "", [], shown

    max_stats = RELAX_STEPS[min(relax, len(RELAX_STEPS) - 1)]
    type_filters, requirements, misc = _scope(item, category)
    equipment, equipment_lines = equipment_floors(item)
    # The level and quality floors are not equipment filters, but they are
    # lines of the query all the same, and these are the only place the
    # report states them.
    if "gem_level" in misc:
        equipment_lines.append(f"gem level ≥ {misc['gem_level']['min']}")
    if "area_level" in misc:
        equipment_lines.append(f"area level ≥ {misc['area_level']['min']}")
    if "quality" in type_filters:
        equipment_lines.append(f"quality ≥ {type_filters['quality']['min']}%")

    ladder = rank(item, category, index, notables, max_stats)
    # The granted skill is exempt from the widening cap. Dropping it would not
    # widen the search, it would change what is being searched for: a Level 20
    # Chaos Bolt wand priced without the Chaos Bolt is priced as a bare wand.
    skill = granted_skill_filter(item)
    # A count group is a stat group of its own, never a member of the `and`.
    skill_filters = [skill] if skill and "type" not in skill else []
    # Nor is what is left of a tablet: a used one is another good.
    uses = uses_filter(item)
    skill_filters += [uses] if uses else []
    skill_groups = [skill] if skill and "type" in skill else []
    # The no-mods rung still keeps one notable. A notable-granting jewel IS
    # its notables — priced without them it is one of ~25,000 Megalomaniacs
    # the index already reports as worth 1 exalted. A unique's flag is the
    # same kind of thing: drop the biome and a Mastered Domain tablet is one
    # of 26,357 the index also reports as worth 1 exalted.
    keep = max(max_stats, 1) if ladder.identity else max_stats
    rarity = rarity_of(item)
    query: dict = {
        "query": {
            "status": {"option": status},
            "filters": {"type_filters": {"filters": type_filters}},
            "stats": [{"type": "and", "filters": skill_filters}, *skill_groups],
        },
        "sort": {"price": "asc"},
    }
    if equipment:
        query["query"]["filters"]["equipment_filters"] = {"filters": equipment}
    if requirements:
        query["query"]["filters"]["req_filters"] = {"filters": requirements}
    endgame = waystone_filters(item, category, only)
    if endgame:
        query["query"]["filters"]["map_filters"] = {"filters": endgame}
    if misc:
        query["query"]["filters"]["misc_filters"] = {"filters": misc}
    # Keyed on the item's RARITY, not on its pricing class. A unique Tablet,
    # Waystone or Relic classifies as ENDGAME — the class decides which
    # market prices it, and those have no index — so gating the name on
    # ItemClass.UNIQUE left it off and searched the whole category: every
    # unique tablet in the game, priced at whichever was cheapest.
    if item.get("name") and rarity is Rarity.UNIQUE:
        query["query"]["name"] = item["name"]

    # A normal, magic or unique item is bought as a BASE, so the base is what
    # the search asks for. Without it the query describes a CATEGORY: an
    # ilvl 81 Heavy Belt matched 5,595 belts and the cheapest were a Double
    # Belt, a Mail Belt and a Wide Belt at 1 exalted, none of them the item in
    # hand. Pinned, the same search matched 4,896 Heavy Belts from 14.
    #
    # A RARE is deliberately left out, a tablet or a Time-Lost jewel aside. It
    # is bought on the mods it rolled, and its base is already bounded by the
    # requirements, which are searched as a cap: that is what separates a
    # Bandit Mace from every one-hander.
    if _bought_as_base(item):
        base = base_type(item)
        if base:
            query["query"]["type"] = base
    # A gem is bought by NAME, and the clipboard's name line is it — not a
    # base from the allowlist, which carries no gem. Without it the query
    # describes a category: every support gem in the game, priced at the
    # cheapest.
    if classify(item) is ItemClass.GEM and item.get("baseType"):
        query["query"]["type"] = item["baseType"]

    # The mods come last: what the item IS must be asked for, so they share
    # what is left of the site's limit.
    room = (COMPLEXITY_LIMIT if limit is None else limit) - complexity(query)
    kept = _affordable(ladder.rows[:keep], room)
    stats = query["query"]["stats"]
    stats[0]["filters"] += [f for f, _ in kept if "type" not in f]
    stats += [f for f, _ in kept if "type" in f]
    searched = [text for _, labels in kept for text in labels]
    # The query as sent, one line per stat filter with the floor it asks at.
    # The skill line already carries its level in its own wording.
    shown = _pin(item) + granted_skill_text(item) + uses_text(item) + equipment_lines + [
        _query_line(f, labels) for f, labels in kept]
    return query, ladder.buyer, searched, shown


def _query_line(f: dict, labels: list[str]) -> str:
    """One stat filter as the report shows it: its wording and its floor."""
    def fmt(value) -> str:
        return str(int(value)) if float(value).is_integer() else str(value)

    if "type" in f:
        # An or-group is one mod asked for under several ids; the ids share
        # one minimum and the wording is what the reader needs.
        return _query_line(f["filters"][0], labels)
    fid = f.get("id", "")
    minimum = (f.get("value") or {}).get("min")
    # Only a SUM is a total. Movement speed searches under a pseudo id too,
    # and printed as "total pseudo.pseudo increased movement speed".
    if fid.startswith("pseudo.pseudo_total_"):
        name = fid.removeprefix("pseudo.pseudo_total_").replace("_", " ")
        return f"total {name} ≥ {fmt(minimum)}"
    if minimum is None and "max" in f.get("value", {}):
        # "20% reduced" is filed as -20, and at most that is at least as good.
        most = f["value"]["max"]
        return f"{labels[0]} ≥ {fmt(-most)}" if REDUCED.search(labels[0]) \
            else f"{labels[0]} ≤ {fmt(most)}"
    if minimum is None:
        # A notable or a flag: the id alone is the whole filter.
        return labels[0]
    return f"{labels[0]} ≥ {fmt(minimum)}"


def build_query(
    item: dict,
    category: str,
    index: dict[str, ModEntry],
    notables: dict[str, tuple[str, ...]],
    status: str = "any",
    relax: int = 0,
    only: tuple[str, ...] | None = None,
) -> dict:
    return _build(item, category, index, notables, status, relax, only)[0]


def explain_query(
    item: dict,
    index: dict[str, ModEntry],
    notables: dict[str, tuple[str, ...]],
    relax: int = 0,
) -> list[str]:
    """The stat filters a rung sends, each with the floor it asks at.

    The breakdown highlights which mods drove the search; these lines show
    the search itself — the pseudo sums and the floors — which nothing else
    in the output states.
    """
    return _build(item, category_for(item) or "", index, notables,
                  relax=relax)[3]


def query_hash(query: dict) -> str:
    return hashlib.sha256(json.dumps(query, sort_keys=True).encode()).hexdigest()[:16]


def explain_selection(
    item: dict,
    index: dict[str, ModEntry],
    notables: dict[str, tuple[str, ...]],
    relax: int = 0,
    limit: int | None = None,
) -> tuple[str | None, list[str]]:
    """Which stats the query will search on, and the buyer group behind them.

    Surfaced in the output because this is the judgement the tool exists to
    make. A price-check overlay leaves it to the player, whose knowledge of
    which stats synergize comes from having played the archetype.

    Read off the query itself rather than worked out again. Derived twice it
    drifted: a +61 Spirit roll went into every rung of a chest's search as an
    or-group over its two stat ids, while this reported it at rung 0 and
    dropped it at rung 2 — so the breakdown showed the item's best mod as one
    the price did not rest on.
    """
    _, group, searched, _ = _build(
        item, category_for(item) or "", index, notables, relax=relax, limit=limit)
    return (group or None), searched


def searched_item_texts(item: dict, index, notables, relax: int = 0,
                        limit: int | None = None) -> list[str]:
    """The item's OWN wording for the mods that went into the query.

    explain_selection returns the allowlist's canonical text ("# to
    Dexterity"); highlighting the breakdown needs the item's ("+31 to
    Dexterity").
    """
    _, canonical = explain_selection(item, index, notables, relax=relax, limit=limit)
    wanted = {countless(normalize_mod(text)) for text in canonical}
    out = []
    for text in searchable_mods(item):
        if countless(normalize_mod(text)) in wanted:
            out.append(text)
    # Mods riding an equipment filter and the granted skill survive every
    # rung, so they are always lit. Appended here rather than in the caller:
    # cli adding implicits on its own lit the ring's implicit at a rung that
    # had dropped the chaos total it rides in.
    for text in defence_mod_texts(item) + granted_skill_text(item):
        if text not in out:
            out.append(text)
    return out
