"""Which stat filters a search keeps, and in what order it gives them up."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from sox.valuation.allowlists import ModEntry
from sox.valuation.categories import category_for
from sox.valuation.classify import Rarity, rarity_of
from sox.valuation.defences import defence_seed
from sox.valuation.equipment import defence_mod_texts
from sox.valuation.mods import (
    DEFENCE_FAMILY,
    coherence_keys,
    dominant_archetype,
    match_less,
    match_mod,
    matched,
    normalize_mod,
    select_synergistic,
    strip_annotation,
    survival_class,
)
from sox.valuation.pseudo import ordered_pseudo_totals
from sox.valuation.rolls import CHARM_SLOTS, LOW_IS_BEST, SEED, parse_values
from sox.valuation.stat_filters import (
    RELIC_MODS,
    filter_value,
    flag_stat_ids,
    redoable_instills,
    regroup,
    rolled_values,
    searchable_mods,
    stat_ids_for,
)
from sox.valuation.tablets import is_tablet, mod_rows

# One stat filter, and the wordings the report shows it as.
Row = tuple[dict, list[str]]


class _Notable:
    """A notable allocation, which has exact ids and no numeric minimum."""

    __slots__ = ("ids",)

    def __init__(self, ids: tuple[str, ...]) -> None:
        self.ids = ids


class _Flag:
    """A unique's value-less mod: exact ids, and no minimum to ask for."""

    __slots__ = ("ids",)

    def __init__(self, ids: tuple[str, ...]) -> None:
        self.ids = ids


@dataclass(frozen=True)
class Ladder:
    rows: list[Row]      # every stat filter, the one kept longest first
    identity: bool       # led by a rolled notable or a flag: one is always kept
    buyer: str           # the archetype the search is for, or ""


# Notables ARE the value of a Megalomaniac, so they outrank every mod and
# are trimmed last. They still take part in the ladder: an exact pair is
# often unlisted, while "a Megalomaniac with this one notable" usually is,
# and that single notable is what the item is really worth.
NOTABLE_WEIGHT = 99
# Ranked with the notables and for the same reason: a flag is what the
# item IS, not what it is worth, so widening must drop mods around it
# rather than dropping it.
FLAG_WEIGHT = 99


def _searchable(item: dict, index: dict[str, ModEntry], notables: dict[str, tuple[str, ...]],
                covered: set[str]) -> list[tuple[int, str, object]]:
    """(weight, the item's wording, what to search) per mod nothing covers yet."""
    scored: list[tuple[int, str, object]] = []
    instills = redoable_instills(item)
    for text in searchable_mods(item):
        if text in covered:
            continue
        if text.startswith("Allocates "):
            # An uncorrupted amulet's instill is not the good: the buyer can
            # instill their own, so it is neither scored nor searched. Kept
            # in, it pinned "Allocates Warlord Leader" through every rung
            # while the +3 minion skills and the ES were widened away, and
            # the price was any rare amulet with that notable. Corruption
            # closes the socket, and then the instill is bought with the
            # item. A ROLLED notable — a Megalomaniac's — is identity and
            # is never an enchant.
            if text in instills:
                continue
            # Through the annotation: the amulet says "Allocates The Soul
            # Meridian — Unscalable Value", and the tag is not part of the
            # notable's name. Left on, the lookup missed and the item's most
            # valuable line was neither scored nor searched.
            ids = notables.get(
                strip_annotation(text[len("Allocates "):]).strip())
            if ids:
                scored.append((NOTABLE_WEIGHT, text, _Notable(ids)))
            continue
        # A flag is checked before the allowlist because the allowlist has
        # nothing to say about it: there is no roll to weigh, so it never
        # earned an entry of any weight.
        ids = flag_stat_ids(item, text)
        if ids is not None:
            scored.append((FLAG_WEIGHT, text, _Flag(ids)))
            continue
        entry = match_mod(text, index) or match_less(text, index)
        if entry is None:
            continue  # never guess a stat id
        if _pooled(entry, item) and (text in (item.get("implicitMods") or [])
                                     or any(e.ids == entry.ids for _, _, e in scored)):
            continue  # one line asks for them all, and never the base's own
        # A COPY per occurrence, because the allowlist hands back one shared
        # entry per wording and an item can carry that wording twice: an Iron
        # Ring's implicit and its Flaring prefix are both "Adds # to #
        # Physical Damage to Attacks". The maps below are keyed on entry
        # identity, so one shared object made the two mods one — the Tier-1
        # prefix, 12 to 31, was asked for as the implicit's floor of 2.5,
        # twice, and never as itself. The search then described any Iron Ring
        # with the base implicit, and priced a 1-divine ring at 1 exalted.
        scored.append((entry.weight, text, replace(entry)))
    return scored


def _worst(span: tuple[float, float, float], text: str) -> float:
    """The worst roll of a range. "14(15-10)% reduced Charges used" prints its
    range from the best end, as a minus of the increase it is filed under."""
    return max(span[1:]) if LOW_IS_BEST.search(text) else min(span[1:])


def _any_of(ids: Sequence[str], value: dict, text: str) -> Row:
    """One mod as a filter, or as "at least one of these" when it has more ids."""
    filters = [{"id": stat_id, "value": value} for stat_id in ids]
    if len(filters) == 1:
        return filters[0], [text]
    return {"type": "count", "value": {"min": 1}, "filters": filters}, [text]


def _pooled(entry: ModEntry, item: dict) -> bool:
    """A mod the site counts from every source at once: movement speed, save
    on a relic, where it is a stat of its own."""
    return category_for(item) not in RELIC_MODS \
        and entry.ids[:1] == ["pseudo.pseudo_increased_movement_speed"]


def _mod_row(item: dict, category: str, entry: ModEntry, text: str) -> Row | None:
    """One mod as a stat filter, or None when no id can ask for it."""
    if _pooled(entry, item):
        # 30% on boots with 5% more from a corruption is 35% to the site.
        lines = [t for t in searchable_mods(item) if normalize_mod(t) == normalize_mod(text)]
        ranges = {} if rarity_of(item) is Rarity.UNIQUE else item.get("modRanges") or {}
        total = sum(min(ranges.get(t) or parse_values(t)) for t in lines)
        return _any_of(entry.ids, {"min": round(total, 2)}, entry.text)
    # None when the mod has no roll: a listing carries "Immune to Chill" or not.
    minimum = filter_value(entry.text, parse_values(text))
    # A roll one point under ours is the same good at the same tier, so
    # the floor of the roll's own range is the honest minimum — exactly
    # as implicits already search. Gale Nail, live: five minimums at the
    # exact rolls matched 0 listings, because every same-tier near-copy
    # rolled a point under on some axis (leech 7.76 against 7.81), and
    # the ladder, able only to drop whole mods, then priced the ring at
    # the 1 ex junk floor while the same-tier market sat at 3-20 ex.
    # Single-value mods only: an added-damage filter compares the
    # AVERAGE of its two numbers, and modRanges holds one roll's range,
    # not the average's — flooring it would compare the wrong quantity.
    # NOT for uniques: there is no same-tier near-copy of a unique, only
    # a worse one, and the roll is the only thing separating copies —
    # exactly as the defences already search. Erian's Cobble, live: every
    # mod rolls from 0, so its floors asked for any copy at all — 112
    # listings at 1 ex, the roll that escalated it never in the query.
    # NOT for charm slots: two asked 2.9 times what one did on the same belt
    # (1.4 to 6.0 times, over 264 rares).
    span = None if CHARM_SLOTS.search(text) else (item.get("modRanges") or {}).get(text)
    if span and rarity_of(item) is not Rarity.UNIQUE and minimum is not None \
            and len(rolled_values(entry.text, parse_values(text))) == 1:
        minimum = _worst((minimum, minimum, *span[1:]), text)
    ids = stat_ids_for(entry, category)
    if not ids:
        return None
    # A Corruption Enhancement reads like an explicit mod but is filed under
    # the enchant group; searching it as explicit returned 0 listings where
    # enchant returned thousands.
    if text in (item.get("enchantMods") or []):
        ids = regroup(ids, "enchant")
    elif ids[0].startswith("enchant."):
        return None     # the wording is a corruption's alone, and this is none
    elif text in (item.get("implicitMods") or []):
        # The implicit twin is a different stat id, not a prefix swap on
        # the same one, so it comes from the allowlist rather than
        # regroup(). Without a twin the mod cannot be searched at all —
        # asking the explicit table about an implicit returns nothing, so
        # omitting it beats sending a filter that matches no listing.
        if not entry.implicit_ids:
            return None
        ids = entry.implicit_ids
        # An implicit comes with the base rather than being rolled onto
        # it, so the buyer is shopping for the base and will take any roll
        # of it. Filtering at ours would drop the same base over a
        # difference nobody is paying for, so the floor of the range is
        # the honest minimum.
        if span and minimum is not None:
            minimum = _worst(span, text)
    if minimum is None or SEED.search(entry.text):
        value = {}
    elif entry.less:
        value = {"max": -round(minimum, 2)}
    elif LOW_IS_BEST.search(entry.text):
        # A drawback: a floor would ask for the copies as bad as ours or worse.
        value = {"max": round(minimum, 2)}
    else:
        value = {"min": round(minimum, 2)}
    # One mod, several ids the listing might carry it under — Spirit is
    # local on a sceptre and global on an amulet — so it is asked for as
    # "at least one of these". It is still ONE mod and takes one place in
    # the ladder: kept outside it, an or-group could not be widened away
    # and rungs 0 and 1 built the identical query.
    return _any_of(ids, value, entry.text)


def rank(item: dict, category: str, index: dict[str, ModEntry],
         notables: dict[str, tuple[str, ...]], max_stats: int) -> Ladder:
    """The item's stat filters in the order they survive widening.

    The order everything survives widening, front kept longest:

      1. identity — unique flags, and notables the item ROLLED (a
         Megalomaniac's cannot be changed; drop one and the search
         describes a different item)
      2. archetype — the pseudo totals and mods the dominant buyer
         filters on
      3. anointed notables — an anoint can be re-anointed, so it is a mod
         of the amulet, not its identity
      4. generic value — defence totals and mods (life, resistances)
         every buyer pays for whatever their build
      5. unrelated — mods and totals serving some OTHER buyer. An attack
         mod on a minion ring constrains the comparables while describing
         nobody who would buy it; it outlived a 36% chaos-res total, and
         the rung that priced the ring searched a buyer who does not exist.
    """
    # A tablet's mods are for no build; what each moves is measured. A unique
    # one is its flag, like any other unique.
    if is_tablet(item) and rarity_of(item) is not Rarity.UNIQUE:
        return Ladder(mod_rows(item), False, "")

    # A mod already covered by an equipment filter must not also be a stat
    # filter: the item's total includes it, so constraining both asks for it
    # twice. Spirit is the case that matters — local on a sceptre, where the
    # filter covers it, but global on an amulet, where it must stay a stat.
    covered = set(defence_mod_texts(item))

    # Stats with a pseudo total are searched as that total instead, so their
    # mods must not also appear individually.
    #
    # A total that does not serve the item's archetype is still searched — the
    # resistances on an attack ring are worth something — but it goes in
    # BEHIND the mods that do, so widening drops it first. Ahead of them, an
    # Intelligence total on an elemental weapon constrained the search to
    # items carrying Intelligence, which most comparables do not: that alone
    # moved a 3ex quarterstaff to a 50ex median.
    # A relic's stats are its own and add up to no total of the site's.
    totals, off_archetype = ([], []) if category in RELIC_MODS else \
        ordered_pseudo_totals(item, index)
    for _pseudo_id, _value, used in totals + off_archetype:
        covered.update(used)
    scored = _searchable(item, index, notables, covered)

    # Choose stats that SYNERGIZE, not merely the heaviest ones. Selecting by
    # weight alone can mix archetypes and describe a buyer who does not exist.
    notable_items = [(w, t, e) for w, t, e in scored if isinstance(e, _Notable)]
    flag_items = [(w, t, e) for w, t, e in scored if isinstance(e, _Flag)]
    mod_items = [(w, t, e) for w, t, e in scored
                 if not isinstance(e, (_Notable, _Flag))]

    # Judged from the WHOLE item, as the totals above and the label below
    # are. mod_items is what is left once the equipment filters and the
    # totals took theirs, and a judge shown only the leftovers on ES boots
    # saw no buyer and ranked a shock-duration roll over 80% of resistance.
    chosen_entries, order_key = select_synergistic(
        [e for _, _, e in mod_items], max_stats,
        tiers=item.get("modTiers") or {},
        texts={id(e): t for _, t, e in mod_items},
        rolls=item.get("modRanges") or {},
        seed=defence_seed(item),
        desecrated=set(item.get("desecratedMods") or []),
        judge=matched(searchable_mods(item), index),
    )
    by_entry = {id(e): t for _, t, e in mod_items}

    # Every stat filter travels with the wording the report will show it as.
    # The two were derived twice from the same item and drifted: the report
    # named Spirit as searched at one rung and dropped it at the next while
    # the query carried it at every rung, so the breakdown said a mod had been
    # ignored that the price in fact rested on.
    ranked: list[Row] = []

    enchant_texts = set(item.get("enchantMods") or [])
    # An enchant-sourced "Allocates" IS an anoint; a rolled one is identity.
    rolled_notables = [(w, t, e) for w, t, e in notable_items
                       if t not in enchant_texts]
    anointed_notables = [(w, t, e) for w, t, e in notable_items
                         if t in enchant_texts]

    ranked += [_any_of(e.ids, {}, text)
               for _, text, e in rolled_notables]

    # No minimum, because there is no number to put one on. The id alone is
    # the whole filter: the listing either counts as a Forest Map or it does
    # not.
    ranked += [_any_of(e.ids, {}, text)
               for _, text, e in flag_items]

    # On-archetype totals lead the mods they cohere with. With NO cluster
    # they are held back and merged in by rank below: a total had none, so
    # two totals of weight-1 rolls (72% resistance, 12 intelligence) led an
    # amulet's ladder ahead of its +3 minion skills, and rung 3 kept the
    # two of them and dropped the mod.
    cohering_totals: list[tuple[dict, list[str], int]] = []
    for pseudo_id, value, used in totals:
        labels = [e.text if (e := match_mod(t, index)) else t for t in used]
        feeders = [e for t in used if (e := match_mod(t, index)) is not None]
        weight = max((e.weight for e in feeders), default=0)
        # Three rolls or more feeding one total are worth a rank more than
        # the heaviest of them. Onslaught Bond, live: 107 resistance over
        # four lines ranked as one weight-1 roll, under a weight-2 minion
        # enchant, and rung 3 kept life + minion — 3,087 belts at 1 ex —
        # when life + resistance was 1,376 belts from 2 divine.
        if len(feeders) >= 3:
            weight += 1
        cohering_totals.append(({"id": pseudo_id, "value": {"min": value}}, labels, weight))
    if order_key:
        ranked += [(row, labels) for row, labels, _ in cohering_totals]

    cohering_rows: list[Row] = []
    # (weight, desecrated, a total) per cohering row, for the merge below.
    cohering_rank: list[tuple[int, bool, bool]] = []
    desecrated_texts = set(item.get("desecratedMods") or [])
    generic_rows: list[Row] = []
    unrelated_rows: list[Row] = []
    buckets = (cohering_rows, generic_rows, unrelated_rows)
    for entry in chosen_entries:
        text = by_entry[id(entry)]
        row = _mod_row(item, category, entry, text)
        if row is None:
            continue
        klass = survival_class(entry, order_key or None)
        buckets[klass].append(row)
        if klass == 0:
            cohering_rank.append((entry.weight, text in desecrated_texts, False))

    if not order_key:
        # Rank alone decides: a total ranks as its heaviest feeder — a rank
        # higher from three feeders — ahead of a lone mod of the same weight,
        # two rolls describing the item better than one, and behind a
        # desecrated mod, which leads whatever the weights say. Totals
        # arrive heaviest first and keep that order.
        for row, labels, weight in cohering_totals:
            at = next((i for i, (w, bone, total) in enumerate(cohering_rank)
                       if not bone and (w < weight or (w == weight and not total))),
                      len(cohering_rank))
            cohering_rows.insert(at, (row, labels))
            cohering_rank.insert(at, (weight, False, True))

    ranked += cohering_rows
    ranked += [_any_of(e.ids, {}, text)
               for _, text, e in anointed_notables]

    # A total is generic value when any mod feeding it carries the defence
    # tag — resistances and life are bought by every build — and unrelated
    # otherwise: an Intelligence total on an elemental weapon constrained the
    # search to items most comparables do not carry, which alone moved a 3ex
    # quarterstaff to a 50ex median. Unrelated totals sit at the very back.
    generic_totals: list[Row] = []
    unrelated_totals: list[Row] = []
    for pseudo_id, value, used in off_archetype:
        labels = [e.text if (e := match_mod(t, index)) else t for t in used]
        row = ({"id": pseudo_id, "value": {"min": value}}, labels)
        feeders = [e for t in used if (e := match_mod(t, index)) is not None]
        if any("defence" in coherence_keys(e) for e in feeders):
            generic_totals.append(row)
        else:
            unrelated_totals.append(row)

    ranked += generic_totals + generic_rows
    ranked += unrelated_rows + unrelated_totals

    # Named from the ITEM's mods, not from what a rung kept. The archetype is
    # the judge that ordered the whole ladder — cohering mods survive, the
    # rest drop first — so the label and the judge must come from the same
    # derivation. Read off the surviving filters instead, the name drifted or
    # vanished exactly where the reader needs it most: a minion ring widened
    # down to minion crit alone reported no archetype at all.
    group = dominant_archetype(matched(searchable_mods(item), index),
                               seed=defence_seed(item))[0] or ""
    # A defence family is what the item is, not who buys it; when a
    # build-defining mod leads the ladder under one, the search is for
    # that buyer, and "as es" over a minion-first query named the wrong one.
    if group in DEFENCE_FAMILY and chosen_entries \
            and survival_class(chosen_entries[0], group) == 0:
        # A mod of no buyer's names none: "+2 to Level of all Trap Skills".
        group = (*coherence_keys(chosen_entries[0]), "")[0]
    if notable_items:
        group = "notable"
    elif flag_items and not group and rarity_of(item) is Rarity.UNIQUE:
        # A unique tablet IS its flag. A rare carrying an implicit flag —
        # an Unset Ring's skill slot — is still bought on its mods, and
        # keeps its archetype name or none at all.
        group = "variant"
    return Ladder(ranked, bool(rolled_notables or flag_items), group)
