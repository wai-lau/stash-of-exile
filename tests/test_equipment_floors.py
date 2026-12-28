"""The totals an item is searched at: defences, damage and quality, runes out."""

from pathlib import Path

import pytest

from sox import itemtext
from sox.valuation import candidates
from sox.valuation.allowlists import load_bases, load_mods, load_notables
from sox.valuation.categories import category_for
from sox.valuation.mods import build_index
from sox.valuation.query import build_query

FIXTURES = Path(__file__).parent / "fixtures" / "items"
MODS = build_index(load_mods())
NOTABLES = load_notables()


def load(name):
    return itemtext.parse((FIXTURES / f"{name}.txt").read_text())


def _warden_text():
    return Path("tests/fixtures/items/ForgottenWardenTwiceCorrupted.txt").read_text()


def _listed_weapon(physical, elemental, aps):
    """A weapon listing shaped the way the fetch endpoint returns one.

    Measured live: this is a real mace, 64-91 physical and two elemental
    types at 9-13 and 6-86, 1.55 aps. Its `extended` block — what the dps
    filter reads — says dps 232.5, pdps 144.15, edps 88.35.
    """
    return {
        "properties": [
            {"name": "[Physical] Damage", "values": [[physical, 1]]},
            {"name": "[ElementalDamage|Elemental] Damage",
             "values": [[low_high, n] for n, low_high in enumerate(elemental, 5)]},
            {"name": "Attacks per Second", "values": [[str(aps), 0]]},
        ],
        "explicitMods": [],
        "runeMods": [],
    }


def test_a_uniques_defences_are_not_rebuilt_at_its_worst_roll():
    """Every copy of a unique carries the same mods, so the roll is the only
    thing separating them — and it is exactly what is being priced.

    Rebuilding Forgotten Warden's (200-300)% hybrid at 200% asked the market
    for the worst copy of the item in hand: 414 Energy Shield became 312 and
    1355 Evasion became 1021, which live matched 196 listings from 4 divine
    instead of 64 from 10.
    """
    item = itemtext.parse(_warden_text())
    equipment = build_query(item, category_for(item), MODS, NOTABLES)[
        "query"]["filters"]["equipment_filters"]["filters"]
    # The rune's 18% is still removed — its bonus is not the item's — and what
    # is left is filed at 20% quality, which is the unit the ev/es filters
    # compare in. This copy is +27%, so the filter de-rates it rather than
    # inflating it: 1,294 rune-free Evasion is asked for as 1,222. The two
    # rune sockets are floored beside the defences — a listing with fewer is
    # a worse item wearing our numbers.
    assert equipment == {"es": {"min": 373}, "ev": {"min": 1222},
                         "rune_sockets": {"min": 2}}


def test_a_hybrid_defence_mod_counts_for_every_defence_it_names():
    """"increased Evasion and Energy Shield" ends on Energy Shield, so an
    Evasion pattern anchored to the end of the line missed it — the same mod
    adjusted the ES total and left Evasion untouched."""
    from sox.valuation.defences import DEFENCE_PROPERTIES

    def hit(text):
        return sorted({fid for _, (fid, _, pct) in DEFENCE_PROPERTIES.items()
                       if pct.search(text)})

    assert hit("280% increased Evasion and Energy Shield") == ["es", "ev"]
    assert hit("18% increased Armour, Evasion and Energy Shield") == ["ar", "es", "ev"]
    # The end-anchor used to keep these out; the lookaheads do it now.
    assert hit("25% increased Energy Shield Recharge Rate") == []
    assert hit("40% increased Armour Break duration") == []


def test_quality_is_floored_only_above_the_whetstone_baseline():
    """A whetstone takes any listing to 20%, so under the baseline the
    cheaper copy is still a comparable and quality stays unfiltered. Above
    it the quality cannot be bought — and the equipment filters file every
    defence normalised to 20%, so without a floor the extra quality is
    priced at exactly nothing. This Warden is +27% and asks for it."""
    warden = itemtext.parse(_warden_text())
    assert warden["properties"][0]["name"] == "Quality"
    types = build_query(warden, category_for(warden), MODS, NOTABLES)[
        "query"]["filters"]["type_filters"]["filters"]
    assert types["quality"] == {"min": 27}


def test_a_mod_covered_by_an_equipment_filter_is_tagged_as_one():
    """The mod IS searched, but through the item's total.

    Naming its buyer group instead implied a stat filter that is not in the
    query: a mace showed its cold roll as "(elemental)" and its physical roll
    as "(filter)" when both had become the one DPS filter.
    """
    from sox.valuation.candidates import score_rows

    mace = itemtext.parse(
        "Item Class: One Hand Maces\nRarity: Rare\nPain Ram\nBandit Mace\n"
        "--------\nPhysical Damage: 100-211\nCold Damage: 58-97\n"
        "Attacks per Second: 1.45\n--------\nItem Level: 80\n--------\n"
        "{ Prefix Modifier }\nAdds 58(40-60) to 97(80-110) Cold Damage\n"
        "{ Prefix Modifier }\n127(100-129)% increased Physical Damage\n"
        "{ Suffix Modifier }\n+2 to Level of all Attack Skills\n"
    )
    tags = {text: tag for text, _weight, tag in score_rows(mace, MODS, load_bases())}
    assert tags["Adds 58 to 97 Cold Damage"] == "filter"
    assert tags["127% increased Physical Damage"] == "filter"
    assert tags["+2 to Level of all Attack Skills"] == ""


def test_flat_energy_shield_is_searched_where_it_is_global():
    """On an amulet "+30 to maximum Energy Shield" is a global stat with no
    equipment total to ride, so unlisted it could not be searched at all: a
    Rondel of Fragility reported its implicit as unsearchable. On armour the
    same wording is local and already inside the ES total, so it must stay
    out of the stat filters there or it is asked for twice.
    """
    from sox.valuation.query import explain_query

    item = load("RondelOfFragility")
    assert "# to maximum Energy Shield ≥ 20" in explain_query(item, MODS, NOTABLES)
    query = build_query(item, category_for(item), MODS, NOTABLES)
    ids = [f["id"] for f in query["query"]["stats"][0]["filters"]]
    assert "implicit.stat_3489782002" in ids, "the implicit twin, at its floor"
    unsearched = candidates.unsearched_rows(item, MODS, NOTABLES)
    assert not any("Energy Shield" in text for text, _why in unsearched)

    chest = load("SpiritLifeChest")
    query = build_query(chest, category_for(chest), MODS, NOTABLES)
    ids = [f.get("id", "") for f in query["query"]["stats"][0]["filters"]]
    assert not any(i.endswith(("3489782002", "4052037485")) for i in ids), \
        "on armour the ES total already carries it"
    assert "es" in query["query"]["filters"]["equipment_filters"]["filters"]


def test_local_defences_are_searched_as_equipment_filters():
    """Flat and percent Armour/Evasion/ES are not stats on armour.

    The displayed total already contains them, so the total is what gets
    searched. Listing them as stats too would constrain the same thing twice,
    and on the global stat id, which matches nothing on a helmet.

    Flat Energy Shield IS listed — on an amulet it is global and has no total
    to ride — so on armour it has to be kept out of the stats by the query
    builder rather than by the allowlist.
    """
    from sox.valuation.mods import normalize_mod
    from sox.valuation.categories import category_for
    from sox.valuation.query import build_query

    for text in ("#% increased Evasion Rating", "#% increased Armour"):
        assert normalize_mod(text) not in MODS, f"{text} must not be a stat"

    es_helmet = itemtext.parse(
        "Item Class: Helmets\nRarity: Rare\nDragon Visor\nVile Crown\n"
        "--------\nEnergy Shield: 120\n--------\nItem Level: 81\n--------\n"
        "{ Prefix Modifier }\n+40(30-50) to maximum Energy Shield\n"
    )
    query = build_query(es_helmet, category_for(es_helmet), MODS, NOTABLES)
    assert "es" in query["query"]["filters"]["equipment_filters"]["filters"]
    assert query["query"]["stats"][0]["filters"] == [], "the total carries it"

    helmet = itemtext.parse(
        "Item Class: Helmets\nRarity: Rare\nDragon Visor\nFreebooter Cap\n"
        "--------\nEvasion Rating: 485\n--------\nItem Level: 81\n--------\n"
        "{ Prefix Modifier }\n+145(117-150) to Evasion Rating\n"
    )
    query = build_query(helmet, category_for(helmet), MODS, NOTABLES)
    # 457 at the worst roll, filed at 20% quality like every value the ev
    # filter compares against.
    assert query["query"]["filters"]["equipment_filters"]["filters"]["ev"] == {
        "min": round(457 * 1.2)}


def test_equipment_minimum_normalises_to_the_worst_roll():
    """485 Evasion with a +145 mod that could roll 117 is really a 457 item.

    Asking for 485 would exclude the identical item with a worse roll, which
    is exactly a comparable.
    """
    from sox.valuation.defences import DEFENCE_PROPERTIES, equipment_minimum

    filter_id, flat, percent = DEFENCE_PROPERTIES["Evasion Rating"]
    assert filter_id == "ev"
    item = itemtext.parse(
        "Item Class: Helmets\nRarity: Rare\nX\nFreebooter Cap\n"
        "--------\nEvasion Rating: 485\n--------\nItem Level: 81\n--------\n"
        "{ Prefix Modifier }\n+145(117-150) to Evasion Rating\n"
    )
    worst = 485 - 145 + 117
    assert equipment_minimum(item, "Evasion Rating", flat, percent) == round(worst * 1.2)

    # With no roll range reported, the total stands as-is.
    plain = itemtext.parse(
        "Item Class: Helmets\nRarity: Rare\nX\nFreebooter Cap\n"
        "--------\nEvasion Rating: 485\n--------\nItem Level: 81\n"
    )
    assert equipment_minimum(plain, "Evasion Rating", flat, percent) == round(485 * 1.2)


def test_a_weapon_is_searched_on_its_dps():
    """DPS is what a weapon is shopped on — the number the tooltip already
    worked out, not the mods behind it.

    Attack speed, crit and sockets stay unconstrained: speed and crit are
    traded off against damage rather than added to it, so a minimum on either
    excludes comparables rather than weak items.
    """
    from sox.valuation.categories import category_for
    from sox.valuation.query import build_query

    staff = itemtext.parse(
        "Item Class: Quarterstaves\nRarity: Rare\nX\nBolting Quarterstaff\n"
        "--------\nPhysical Damage: 54-219\nCold Damage: 121-183\n"
        "Attacks per Second: 1.40\n"
        "--------\nItem Level: 81\n--------\n"
        "{ Prefix Modifier }\nAdds 121 to 183 Cold Damage\n"
    )
    equipment = build_query(staff, category_for(staff), MODS, NOTABLES)[
        "query"]["filters"]["equipment_filters"]["filters"]
    # (136.5 physical filed at 20% quality + 152 cold) * 1.40. Quality raises
    # physical damage and nothing else, and the dps the filter compares
    # against is filed at 20% of it — measured on four listed maces.
    #
    # Total only: splitting it into pdps and edps pins the SOURCE, and a
    # weapon reaching the same DPS through fire instead of cold is a
    # comparable. Live, all three filters left 65 matches where DPS alone
    # left 995.
    assert equipment == {"dps": {"min": round((136.5 * 1.2 + 152) * 1.40, 1)}}


def test_a_damage_mod_covered_by_dps_is_not_also_a_stat_filter():
    """Left as a stat filter it would be asked for twice — and worse, it pins
    the SOURCE: a weapon with the same elemental DPS rolled as fire instead of
    cold is a comparable, and "Adds # to # Cold Damage" excludes it."""
    from sox.valuation.categories import category_for
    from sox.valuation.equipment import defence_mod_texts
    from sox.valuation.query import build_query

    mace = itemtext.parse(
        "Item Class: One Hand Maces\nRarity: Rare\nPain Ram\nBandit Mace\n"
        "--------\nPhysical Damage: 100-200\nCold Damage: 58-97\n"
        "Attacks per Second: 1.55\n--------\nItem Level: 80\n--------\n"
        "{ Prefix Modifier }\nAdds 58(40-60) to 97(80-110) Cold Damage\n"
        "{ Prefix Modifier }\n127(100-129)% increased Physical Damage\n"
        "{ Suffix Modifier }\n+2 to Level of all Attack Skills\n"
    )
    assert defence_mod_texts(mace) == [
        "Adds 58 to 97 Cold Damage", "127% increased Physical Damage"]
    ids = [f["id"] for g in build_query(mace, category_for(mace), MODS, NOTABLES)[
        "query"]["stats"] for f in g["filters"]]
    assert ids == ["explicit.stat_3035140377"], "only the attack-level mod is left"


def test_percent_defence_mods_are_normalised_multiplicatively():
    """A percent roll scales the base, so it cannot be subtracted.

    A sceptre showing 152 Spirit from a 52%(51-55) roll has a base of 100, so
    at the worst roll it would show 151.
    """
    from sox.valuation.defences import DEFENCE_PROPERTIES, equipment_minimum

    _, flat, percent = DEFENCE_PROPERTIES["Spirit"]
    item = itemtext.parse(
        "Item Class: Sceptres\nRarity: Rare\nX\nRattling Sceptre\n"
        "--------\nSpirit: 152\n--------\nItem Level: 81\n--------\n"
        "{ Prefix Modifier }\n52(51-55)% increased Spirit\n"
    )
    assert equipment_minimum(item, "Spirit", flat, percent) == 151


def test_block_and_ward_are_equipment_filters_not_stats():
    from sox.valuation.mods import normalize_mod

    for text in ("#% increased Block chance", "# to maximum Runic Ward",
                 "#% increased maximum Runic Ward"):
        assert normalize_mod(text) not in MODS, f"{text} must not be a stat"


def test_a_local_mod_is_never_constrained_twice():
    """Spirit is local on a sceptre and global on an amulet.

    On the sceptre the equipment filter covers it, so it must not also appear
    as a stat filter; on the amulet there is no such property, so it must.
    """
    from sox.valuation.categories import category_for
    from sox.valuation.query import build_query

    sceptre = itemtext.parse(
        "Item Class: Sceptres\nRarity: Rare\nX\nRattling Sceptre\n"
        "--------\nSpirit: 152\n--------\nItem Level: 81\n--------\n"
        "{ Prefix Modifier }\n52(51-55)% increased Spirit\n"
    )
    def all_stats(query):
        # An ambiguous mod lands in its own OR group, not the "and" group.
        return [f for group in query["query"]["stats"] for f in group["filters"]]

    query = build_query(sceptre, category_for(sceptre), MODS, NOTABLES)
    assert query["query"]["filters"]["equipment_filters"]["filters"]["spirit"]
    assert all_stats(query) == [], "already covered by the equipment filter"

    amulet = itemtext.parse(
        "Item Class: Amulets\nRarity: Rare\nX\nLapis Amulet\n"
        "--------\nItem Level: 81\n--------\n"
        "{ Prefix Modifier }\n+30 to Spirit\n"
    )
    query = build_query(amulet, category_for(amulet), MODS, NOTABLES)
    assert "equipment_filters" not in query["query"]["filters"]
    assert all_stats(query), "must stay a stat filter here"


def test_a_defence_floor_is_filed_at_twenty_percent_quality():
    """The filters do not compare the number the item shows.

    Measured live on a Corpsewade Iron Greaves listing: the item's Armour
    property reads 78 and its `extended` block — the field the `ar` filter
    reads — says 94, which is 78 x 1.2 at 0% quality. A search for "at least
    my 94 Armour" was therefore asking for items a fifth weaker than ours.

    It cuts both ways. Above 20% the filter DE-rates: a +27% Forgotten Warden
    showing 1,294 rune-free Evasion is filed at 1,222.
    """
    from sox.valuation.defences import DEFENCE_PROPERTIES, equipment_minimum

    _, flat, percent = DEFENCE_PROPERTIES["Armour"]
    head = ("Item Class: Boots\nRarity: Rare\nX\nIron Greaves\n"
            "--------\n{quality}Armour: 94\n--------\nItem Level: 81\n")

    plain = itemtext.parse(head.format(quality=""))
    assert equipment_minimum(plain, "Armour", flat, percent) == round(94 * 1.2)

    keen = itemtext.parse(head.format(quality="Quality: +20% (augmented)\n"))
    assert equipment_minimum(keen, "Armour", flat, percent) == 94, "already filed"

    rich = itemtext.parse(head.format(quality="Quality: +30% (augmented)\n"))
    assert equipment_minimum(rich, "Armour", flat, percent) == round(94 * 1.2 / 1.3)


def test_spirit_and_block_are_left_at_face_value():
    """These three are compared at face value, which was measured.

    `extended` reports ar, es and ev and nothing else. Pinning `spirit` to
    exactly 100 returns sceptres SHOWING 100 at +10%, +11%, +12%, +13% and
    +14% quality alike; a filed filter would have excluded every one of them.
    """
    from sox.valuation.defences import DEFENCE_PROPERTIES, equipment_minimum

    _, flat, percent = DEFENCE_PROPERTIES["Spirit"]
    item = itemtext.parse(
        "Item Class: Sceptres\nRarity: Rare\nX\nRattling Sceptre\n"
        "--------\nQuality: +20% (augmented)\nSpirit: 100\n"
        "--------\nItem Level: 81\n"
    )
    assert equipment_minimum(item, "Spirit", flat, percent) == 100


def test_physical_dps_is_filed_at_twenty_percent_quality_and_elemental_is_not():
    """Measured on four listed two-hand maces, against their own `extended`
    block — the field the dps filter reads.

    A +17% mace showing 112-160 physical at 1.10 aps is filed at 153.45 pdps,
    which is the average rebuilt at 20% quality. A +16% mace showing 1-7
    lightning is filed at 4.4 edps, exactly as shown: quality raises physical
    damage and nothing else.
    """
    from sox.valuation.damage import rune_free_dps

    head = ("Item Class: Two Hand Maces\nRarity: Rare\nX\nY\n--------\n"
            "Quality: +{q}% (augmented)\n{damage}Attacks per Second: 1.10\n"
            "--------\nItem Level: 81\n")

    physical = itemtext.parse(head.format(q=17, damage="Physical Damage: 112-160\n"))
    assert rune_free_dps(physical) == pytest.approx(153.45, abs=0.05)

    mixed = itemtext.parse(head.format(
        q=16, damage="Physical Damage: 128-174\nLightning Damage: 1-7\n"))
    assert rune_free_dps(mixed) == pytest.approx(176.0, abs=0.3)


def test_a_listings_damage_is_read_through_its_markup():
    """A listing names the line "[Physical] Damage", and an exact-name lookup
    found no physical damage on ANY listing — a mace's dps came out 124.7
    against the 216.78 the API had already worked out from the same item."""
    from sox.valuation.damage import rune_free_dps

    mace = _listed_weapon("64-91", ["9-13", "6-86"], 1.55)
    assert rune_free_dps(mace) == pytest.approx(232.5, abs=0.5)


def test_a_second_elemental_type_is_not_lost_with_the_first():
    """One elemental type is named — "Fire Damage: 66-106" — and two are not:
    both collapse into an "Elemental Damage" line carrying a range apiece.

    Read at the named lines alone, a weapon with two of them had NO elemental
    damage at all, so exalting a lightning roll onto a fire mace dropped its
    dps floor instead of raising it and moved the search from 2,659 listings
    to 5,083 cheaper ones. The score went up and the price went down.
    """
    from sox.valuation.damage import rune_free_dps

    head = ("Item Class: One Hand Maces\nRarity: Rare\nFoe Blow\nMarauding Mace\n"
            "--------\nPhysical Damage: 45-85\n{elemental}\n"
            "Attacks per Second: 1.25\n--------\nItem Level: 82\n")
    fire = itemtext.parse(head.format(elemental="Fire Damage: 43-56"))
    both = itemtext.parse(head.format(elemental="Elemental Damage: 43-56, 2-27"))
    assert rune_free_dps(both) > rune_free_dps(fire), "a roll added is damage added"
    # 65 physical filed at 20% quality, plus 49.5 fire and 14.5 lightning.
    assert rune_free_dps(both) == pytest.approx((65 * 1.2 + 64) * 1.25, abs=0.05)


def test_every_range_on_one_line_counts():
    from sox.valuation.damage import _average_range

    assert _average_range("43-56, 2-27") == 49.5 + 14.5
    assert _average_range("45-85") == 65.0
    assert _average_range(None) == 0.0
