"""Which buyer an item is for, and when it is for none in particular."""

from pathlib import Path

from sox import itemtext
from sox.valuation.allowlists import load_bases, load_mods, load_notables
from sox.valuation.mods import build_index
from sox.valuation.query import explain_selection

FIXTURES = Path(__file__).parent / "fixtures" / "items"
MODS = build_index(load_mods())
NOTABLES = load_notables()
BASES = load_bases()


def load(name):
    return itemtext.parse((FIXTURES / f"{name}.txt").read_text())


def test_conditional_minion_damage_counts_toward_the_cluster():
    """Corruption Hold's fourth minion mod scored +0, was never searched at
    any rung, and did not count toward coherence — the wording was simply
    missing from the curated allowlist while GGG's stats table carries it."""
    from sox.valuation.mods import coherence_keys, match_mod

    entry = match_mod(
        "Minions deal 25% increased Damage if you've Hit Recently", MODS)
    assert entry is not None
    assert "minion" in coherence_keys(entry)


def test_generic_value_does_not_elect_the_buyer():
    """Three resistance rolls out-voted the ring's minion mod: their
    "elemental" tag crowned an elemental buyer, the minion mod became
    unrelated, and widening dropped the one mod the market prices the ring
    on. Generic value is paid by every buyer — it cannot say who the buyer
    IS. Measured live: the comparables carrying the minion mod listed at
    5-49 div while the res-and-fire search floored at 75 ex."""
    from sox.valuation.mods import dominant_archetype, matched
    from sox.valuation.stat_filters import searchable_mods

    ring = load("UnsetRing")
    group, _ = dominant_archetype(matched(searchable_mods(ring), MODS))
    assert group is None, "fire 1, minion 1 — the res votes must not count"

    _, searched = explain_selection(ring, MODS, NOTABLES, relax=2)
    assert "Minions deal #% increased Damage if you've Hit Recently" in searched


def test_coherence_reports_but_does_not_gate_the_search():
    """Coherence picks WHICH stats to search on, not WHETHER to search.

    A low score is worth reporting — it says the item is unremarkable — but
    withholding the price on account of it answers a question nobody asked.
    """
    from sox.pricing import wants_search
    from sox.valuation import candidates
    from sox.valuation.allowlists import load_bases, load_uniques

    # Corrupted, so no open-affix bonus, and only a weight-1 resistance.
    item = itemtext.parse(
        "Item Class: Helmets\nRarity: Rare\nDragon Visor\nFreebooter Cap\n"
        "--------\nItem Level: 70\n--------\n"
        "{ Suffix Modifier }\n+8% to Fire Resistance\n"
        "--------\nCorrupted\n"
    )
    verdict = candidates.assess(item, None, MODS, load_bases(), load_uniques())
    assert not verdict.should_search, "still scored as unremarkable"
    assert verdict.score >= 0, "and the score is still reported"
    assert wants_search(verdict, None, item), "but it is priced anyway"


def test_a_group_of_one_is_not_a_cluster():
    """With every archetype at a count of one, the winner is arbitrary.

    A helmet whose mods each served a different archetype was ordered by
    whichever was seen first, putting an incidental mana roll ahead of the
    item's only build-defining mod.
    """
    from sox.valuation.mods import dominant_archetype, matched
    from sox.valuation.query import explain_selection
    from sox.valuation.stat_filters import searchable_mods

    # An amulet: no defence property, so nothing seeds the count and every
    # archetype is a group of one.
    item = itemtext.parse(
        "Item Class: Amulets\nRarity: Rare\nX\nLapis Amulet\n"
        "--------\nItem Level: 81\n--------\n"
        "{ Suffix Modifier }\n+23(20-28) to maximum Mana\n"
        "{ Suffix Modifier }\n+24(20-26) to Intelligence\n"
        "{ Suffix Modifier }\n+29(25-32) to Accuracy Rating\n"
    )
    group, _ = dominant_archetype(matched(searchable_mods(item), MODS))
    assert group is None, "one mod per archetype is not a cluster"

    named, stats = explain_selection(item, MODS, NOTABLES)
    assert named is None or named == ""
    assert stats[0] == "# to maximum Mana", "highest weight leads"


def test_the_items_own_defence_type_counts_toward_coherence():
    """An ES chest is an ES item before any mod is read.

    A recharge-rate mod on an Energy Shield base serves the same buyer the
    base does; the same mod on a ring serves nobody in particular.
    """
    from sox.valuation.candidates import coherence_of
    from sox.valuation.defences import defence_seed

    chest = itemtext.parse(
        "Item Class: Body Armours\nRarity: Rare\nX\nVaal Regalia\n"
        "--------\nEnergy Shield: 500\n--------\nItem Level: 82\n--------\n"
        "{ Suffix Modifier }\n25(20-30)% increased Energy Shield Recharge Rate\n"
    )
    assert defence_seed(chest) == {"es": 1}
    group, count, _ = coherence_of(chest, MODS)
    assert group == "es", "the base names the archetype, not the umbrella tag"
    assert count == 2, "the base and the mod cluster together"

    # The same mod on a ring has nothing to cluster with.
    ring = itemtext.parse(
        "Item Class: Rings\nRarity: Rare\nX\nGold Ring\n"
        "--------\nItem Level: 82\n--------\n"
        "{ Suffix Modifier }\n25(20-30)% increased Energy Shield Recharge Rate\n"
    )
    assert defence_seed(ring) == {}
    group, ring_count, _ = coherence_of(ring, MODS)
    assert group is None and ring_count < 2


def test_an_archetype_tie_is_broken_by_weight_not_by_parse_order():
    """A hybrid weapon is 2-2 constantly, and taking the first was a coin flip.

    A Bandit Mace with two elemental mods and two physical ones counted
    elemental 2, physical 2, and 'elemental' won only because the cold roll
    was parsed first.
    """
    from sox.valuation.mods import dominant_archetype, matched
    from sox.valuation.candidates import item_mods

    item = itemtext.parse(
        "Item Class: One Hand Maces\nRarity: Rare\nPain Ram\nBandit Mace\n"
        "--------\nItem Level: 80\n--------\n"
        "{ Prefix Modifier }\nAdds 58(40-60) to 97(80-110) Cold Damage\n"
        "{ Prefix Modifier }\n127(100-129)% increased Physical Damage\n"
        "{ Prefix Modifier }\nAdds 5(4-8) to 195(150-200) Lightning Damage\n"
        "{ Suffix Modifier }\nLeeches 7.85(5-8)% of Physical Damage as Mana\n"
    )
    entries = matched(item_mods(item), MODS)
    # elemental: two weight-3 mods. physical: one weight-3 and one weight-2.
    assert dominant_archetype(entries) == ("elemental", 2)


def test_an_archetype_tied_on_weight_too_is_no_cluster():
    """The item genuinely serves both, and claiming either is worse than
    admitting there is no cluster."""
    from sox.valuation.allowlists import ModEntry
    from sox.valuation.mods import dominant_archetype

    def entry(tag, weight):
        return ModEntry(ids=[], slug="x", text="x", weight=weight,
                        category="c", tags=(tag,))

    tied = [entry("elemental", 3), entry("elemental", 2),
            entry("physical", 3), entry("physical", 2)]
    assert dominant_archetype(tied) == (None, 2)


def test_a_minion_mod_does_not_tie_with_its_own_subtypes():
    """A universal minion mod votes for "minion" AND every subtype at once.

    Three of them therefore counted minion 3, minion:attack 3, minion:caster
    3 and minion:companion 3 — four names for the same three mods, all tied on
    count and weight. The tie rule read that as two buyers and reported "none
    — the mods serve different builds" about a ring carrying minion damage,
    minion crit and minion attack speed. Only a DIFFERENT family can make an
    item ambiguous.
    """
    from sox.valuation.candidates import coherence_of, item_mods, score_gear
    from sox.valuation.mods import dominant_archetype, matched

    ring = itemtext.parse((FIXTURES / "MinionRing.txt").read_text())
    assert dominant_archetype(matched(item_mods(ring), MODS)) == ("minion", 4)
    # Reported as the family, not as one of its subtypes. Four, counting the
    # conditional minion damage the allowlist once missed.
    assert coherence_of(ring, MODS) == ("minion", 4, 1)
    assert score_gear(ring, MODS, BASES)[0] == 13, "12 on mods, +1 for the cluster"


def test_a_genuine_hybrid_is_still_no_cluster():
    """Narrowing the tie rule to one family must not disarm it: two
    elementals against two physicals is still an item serving both."""
    from sox.valuation.allowlists import ModEntry
    from sox.valuation.mods import dominant_archetype

    def entry(tag, weight):
        return ModEntry(ids=[], slug="x", text="x", weight=weight,
                        category="c", tags=(tag,))

    tied = [entry("elemental", 3), entry("elemental", 2),
            entry("physical", 3), entry("physical", 2)]
    assert dominant_archetype(tied) == (None, 2)
