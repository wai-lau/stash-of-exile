"""Which items earn a search, and why: every branch, at its boundary.

Each verdict here decides whether a copy costs a search or takes a free
price, so a boundary off by one either spends the budget or misses an item.
"""

import pytest

from sox.scout import IndexEntry
from sox.valuation.allowlists import BaseRules, ModEntry, UniqueRules
from sox.valuation.candidates import (
    Verdict,
    assess,
    open_affix_bonus,
    qualifies,
    score_gear,
    score_needed,
    should_search_unique,
)
from sox.valuation.classify import ItemClass, Rarity, classify, display_name, rarity_of
from sox.valuation.index_pricer import index_key, index_price_for
from sox.valuation.mods import build_index
from sox.valuation.rolls import (
    roll_percentiles,
    roll_percentiles_from_item,
    roll_score,
    roll_score_from_item,
)


def mod(text, weight, category="misc", tags=()):
    return ModEntry(ids=[text], slug=text, text=text, weight=weight,
                    category=category, tags=tags)


INDEX = build_index([
    mod("# to maximum Life", 3), mod("# to maximum Mana", 2), mod("# to Strength", 1),
])
LIFE, MANA, STRENGTH = "+90 to maximum Life", "+50 to maximum Mana", "+20 to Strength"
BASES = BaseRules(ilvl_tiers=[(82, 3), (75, 1)], slots={}, named={"Fine Bow": 4},
                  avoid={"Bad Belt"}, rune_prefixes={"Runed": 2})
RULES = UniqueRules(thresholds={}, entries={})


def gear(rarity="rare", mods=(), base="Plain Ring", ilvl=70, **more):
    return {"rarity": rarity, "explicitMods": list(mods), "baseType": base,
            "ilvl": ilvl, **more}


@pytest.mark.parametrize("item,score,premium,expected", [
    (gear("magic", [LIFE]), 3, True, (1, "open1")),
    (gear("magic"), 0, True, (2, "open2")),
    (gear("magic"), 4, False, (1, "open2")),
    (gear("magic"), 3, False, (0, "")),
    (gear("magic", [LIFE, MANA]), 5, True, (0, "")),
    (gear("magic", [LIFE], corrupted=True), 5, True, (0, "")),
    (gear("magic", [LIFE], mirrored=True), 5, True, (0, "")),
    (gear("rare", [LIFE]), 5, True, (0, "")),
    (gear("normal"), 5, True, (0, "")),
])
def test_room_left_to_craft(item, score, premium, expected):
    assert open_affix_bonus(item, score, premium) == expected


@pytest.mark.parametrize("item,expected", [
    (gear(mods=[LIFE, MANA]), (5, "mods 5")),
    (gear(), (0, "nothing recognised")),
    (gear(ilvl=75), (0, "ilvl75+")),
    (gear(ilvl=74, base="Fine Bow"), (1, "named-base")),
    (gear(ilvl=82), (0, "ilvl82+")),
    (gear(ilvl=82, base="Runed Ring"), (1, "ilvl82+ · runed")),
    (gear("normal", ilvl=82), (3, "ilvl82+")),
    (gear("normal", ilvl=81), (1, "ilvl75+")),
    (gear("normal", ilvl=82, base="Fine Bow"), (7, "ilvl82+ · named-base")),
    (gear("normal", ilvl=82, base="Bad Belt"), (0, "ilvl82+ · avoid-base")),
    (gear("normal", base="Runedale"), (0, "nothing recognised")),
    (gear("magic", [LIFE], ilvl=82), (7, "mods 3 · open1 +1 · ilvl82+")),
    (gear("magic", [MANA], ilvl=82), (5, "mods 2 · ilvl82+")),
    ({"rarity": "rare", "typeLine": "Fine Bow"}, (1, "named-base")),
])
def test_a_score_and_what_made_it(item, expected):
    assert score_gear(item, INDEX, BASES) == expected


@pytest.mark.parametrize("item,needed", [
    (gear(ilvl=79), 6), (gear(ilvl=80), 4), (gear("magic", ilvl=79), 4),
    ({"rarity": "rare"}, 6),
])
def test_the_score_that_earns_a_search(item, needed):
    assert score_needed(item) == needed
    assert qualifies(item, needed) and not qualifies(item, needed - 1)


def entry(price, explicit=("+(0-100) to maximum Life",), implicit=()):
    return IndexEntry("Thing", price, 50, {"explicit_mods": list(explicit),
                                           "implicit_mods": list(implicit)})


def unique(*mods, **more):
    return {"rarity": "unique", "name": "Thing", "baseType": "Plain Ring",
            "explicitMods": list(mods), **more}


@pytest.mark.parametrize("item,index_entry,reason", [
    (unique("Allocates Acceleration"), entry(1), "notable"),
    (unique("+10 to maximum Life", corrupted=True), entry(10), "corrupted"),
    (unique("+10 to maximum Life"), None, "not-indexed"),
    (unique("+10 to maximum Life"), entry(10, ()), "index-cannot-describe"),
    (unique(), entry(10, ()), None),
    (unique("+10 to maximum Life"), entry(10, (), ("+(0-9) to Strength",)), None),
    (unique("+10 to maximum Life"), entry(5000), "chase-price"),
    (unique("+10 to maximum Life"), entry(4999), None),
    (unique("+75 to maximum Life"), entry(3), "good-roll"),
    (unique("+75 to maximum Life"), entry(2.9), None),
    (unique("+74 to maximum Life"), entry(3), None),
])
def test_when_a_unique_is_worth_a_search(item, index_entry, reason):
    assert should_search_unique(item, index_entry, RULES) == reason


def test_a_uniques_own_ranges_outrank_the_index_template():
    item = unique("+10 to maximum Life", modRanges={"+10 to maximum Life": (10, 0, 10)})
    assert should_search_unique(item, entry(10), RULES) == "good-roll"


def test_the_rules_file_moves_the_thresholds():
    rules = UniqueRules({"chase_price_ex": 100, "good_roll_floor_ex": 20,
                         "roll_score_percentile": 0.5}, {})
    assert should_search_unique(unique("+10 to maximum Life"), entry(100), rules) \
        == "chase-price"
    good = unique("+50 to maximum Life")
    assert should_search_unique(good, entry(20), rules) == "good-roll"
    assert should_search_unique(good, entry(19), rules) is None


@pytest.mark.parametrize("item,index_entry,verdict", [
    ({"typeLine": "Wombgift"}, None, Verdict(False, 0, "unknown-class")),
    ({"typeLine": "Mystery"}, None, Verdict(False, 0, "unknown-class")),
    ({"frameType": 5, "typeLine": "Chaos Orb"}, None, Verdict(False, 0, "index")),
    ({"itemClass": "Skill Gems", "typeLine": "Spark"}, None, Verdict(False, 0, "index")),
    ({"itemClass": "Waystones", "rarity": "rare"}, None, Verdict(True, 0, "no-index")),
    (unique("+10 to maximum Life"), entry(10), Verdict(False, 0, "index")),
    (unique("+10 to maximum Life"), None, Verdict(True, 0, "not-indexed")),
    ({"itemClass": "Jewels", "rarity": "rare", "explicitMods": ["Allocates Acceleration"]},
     None, Verdict(True, 0, "notable")),
    ({"itemClass": "Jewels", "rarity": "rare", "explicitMods": [STRENGTH], "ilvl": 80},
     None, Verdict(False, 1, "mods 1 · ilvl75+")),
    (gear(mods=["Allocates Acceleration"], ilvl=80), None,
     Verdict(False, 0, "ilvl75+")),
    (gear(mods=[LIFE, STRENGTH], ilvl=80), None, Verdict(True, 4, "mods 4 · ilvl75+")),
    (gear(mods=[LIFE, STRENGTH], ilvl=79), None, Verdict(False, 4, "mods 4 · ilvl75+")),
])
def test_the_verdict_for_each_kind_of_item(item, index_entry, verdict):
    assert assess(item, index_entry, INDEX, BASES, RULES) == verdict


@pytest.mark.parametrize("item,expected", [
    ({"name": "Greater Wombgift", "rarity": "unique"}, ItemClass.UNKNOWN),
    ({"itemClass": "Support Gems"}, ItemClass.GEM),
    ({"frameType": 4, "typeLine": "Spark"}, ItemClass.GEM),
    ({"itemClass": "Uncut Whatever Gems", "frameType": 5}, ItemClass.GEM),
    ({"itemClass": "Stackable Currency", "frameType": 5}, ItemClass.CURRENCY),
    ({"itemClass": "Relics", "rarity": "unique"}, ItemClass.ENDGAME),
    ({"name": "Doom", "baseType": "Breach Tablet", "rarity": "rare"}, ItemClass.ENDGAME),
    ({"typeLine": "Simulacrum", "rarity": "normal"}, ItemClass.ENDGAME),
    ({"itemClass": "Jewels", "rarity": "rare", "baseType": "Emerald"}, ItemClass.JEWEL),
    ({"itemClass": "", "rarity": "magic", "baseType": "Time-Lost Jewel"}, ItemClass.JEWEL),
    ({"itemClass": "Jewels", "rarity": "unique", "baseType": "Emerald"}, ItemClass.UNIQUE),
    ({"rarity": "unique", "baseType": "Plain Ring"}, ItemClass.UNIQUE),
    ({"rarity": "normal", "baseType": "Plain Ring"}, ItemClass.GEAR),
    ({"baseType": "Plain Ring"}, ItemClass.UNKNOWN),
])
def test_the_class_each_item_is_priced_as(item, expected):
    assert classify(item) is expected


def test_rarity_comes_from_the_frame_first_and_the_word_second():
    assert rarity_of({"frameType": 3, "rarity": "rare"}) is Rarity.UNIQUE
    assert rarity_of({"frameType": 5, "rarity": "Rare"}) is Rarity.RARE
    assert rarity_of({"rarity": "odd"}) is None
    assert rarity_of({}) is None


def test_a_name_falls_back_to_the_type_and_the_base():
    assert display_name({"name": "A", "typeLine": "B", "baseType": "C"}) == "A"
    assert display_name({"typeLine": "B", "baseType": "C"}) == "B"
    assert display_name({"baseType": "C"}) == "C"


def test_the_index_is_asked_by_a_uniques_name_and_by_any_other_items_base():
    assert index_key({"rarity": "unique", "name": "Thing", "baseType": "Ring"}) == "Thing"
    assert index_key({"rarity": "rare", "name": "Doom", "baseType": "Ring"}) == "Ring"
    assert index_key({"rarity": "rare", "name": "Doom"}) == "Doom"
    known = {"Ring": entry(1), "Doom": entry(2)}
    assert index_price_for({"rarity": "unique", "name": "New", "baseType": "Ring"},
                           known).price_ex == 1
    assert index_price_for({"rarity": "rare", "name": "Doom", "baseType": "Odd"},
                           known).price_ex == 2
    assert index_price_for({"rarity": "rare", "name": "X"}, known) is None


# --- rolls ----------------------------------------------------------------


def test_a_roll_is_placed_in_its_range():
    template = {"explicit_mods": ["+(20-60) to maximum Life"],
                "implicit_mods": ["(5-5)% increased Damage"]}
    assert roll_percentiles(["+30 to maximum Life"], template) == [0.25]
    assert roll_percentiles(["+90 to maximum Life"], template) == [1.0]
    assert roll_percentiles(["+10 to maximum Life"], template) == [0.0]
    assert roll_percentiles(["5% increased Damage"], template) == []
    assert roll_percentiles(["+30 to Strength"], template) == []


@pytest.mark.parametrize("ranged, copied, own, share", [
    # The index keeps the sign of the increase, the game prints it turned round.
    ("(-15--10)% reduced Attack Speed", "13% reduced Attack Speed", (13, 15, 10), 0.4),
    ("(-60--40)% reduced Duration of Bleeding on You",
     "45% reduced Duration of Bleeding on You", (45, 60, 40), 0.25),
    ("(-75--50)% reduced Charges per use", "75% reduced Charges per use", (75, 75, 50), 1.0),
    ("(-20--10)% to Cold Resistance", "-12% to Cold Resistance", (-12, -20, -10), 0.8),
    # Rolling through zero, one template covers both wordings and both signs.
    ("+(-40-40)% to Fire Resistance", "-20% to Fire Resistance", (-20, -40, 40), 0.25),
    ("(-25-25)% reduced Rarity of Items found", "15% increased Rarity of Items found",
     (15, -25, 25), 0.8),
    ("(-25-25)% reduced Rarity of Items found", "20% reduced Rarity of Items found",
     (20, 25, -25), 0.1),
    ("(20-30)% reduced Mana Cost of Skills", "28% reduced Mana Cost of Skills",
     (28, 20, 30), 0.8),
])
def test_a_minus_range_is_read_by_its_sign(ranged, copied, own, share):
    assert roll_percentiles([copied], {"explicit_mods": [ranged]}) == [pytest.approx(share)]
    assert roll_percentiles_from_item({"modRanges": {copied: own}}) == [pytest.approx(share)]


@pytest.mark.parametrize("ranged, copied, share", [
    ("(2-4).7 Life Regeneration per second", "3.5 Life Regeneration per second", 0.75),
    ("Regenerate (1-2).5% of maximum Life per second while Ignited",
     "Regenerate 1.25% of maximum Life per second while Ignited", 0.25),
    ("Skills have (-2--1).76 seconds to Cooldown",
     "Skills have -1.75 seconds to Cooldown", 0.75),
])
def test_decimals_the_index_leaves_behind_a_range_hide_no_roll(ranged, copied, share):
    assert roll_percentiles([copied], {"explicit_mods": [ranged]}) == [pytest.approx(share)]


def test_a_mod_of_two_lines_is_matched_on_the_line_that_rolls():
    first = "(0-150)% increased Effect of Jewel Socket Passive Skills"
    template = {"explicit_mods": [first + "\ncontaining Corrupted Magic Jewels"]}
    copied = ["120% increased Effect of Jewel Socket Passive Skills"]
    assert roll_percentiles(copied, template) == [pytest.approx(0.8)]
    assert roll_percentiles([*copied, "containing Corrupted Magic Jewels"], template) == [
        pytest.approx(0.8)]


@pytest.mark.parametrize("text, rolled, share", [
    ("You take #% of damage from Blocked Hits", (28, 25, 40), 0.8),
    ("#% of Damage taken from Hits bypasses Energy Shield", (23, 15, 25), 0.2),
    ("Gain a random Charge, no more than once every # seconds", (3, 3, 6), 1.0),
    ("Skills have # seconds to Cooldown", (-1.75, -2, -1), 0.75),
    ("Favours at Ritual Altars in Area costs #% increased Tribute", (11, 10, 15), 0.8),
    ("#% increased Charges per use", (110, 100, 150), 0.8),
    ("#% increased Charm Charges used", (5, 10, -10), 0.25),
    # Worded the other way round, and against the index's own minus range.
    ("#% reduced Charm Charges used", (5, 10, -10), 0.75),
    ("#% reduced Charm Charges used", (15, -10, -30), 0.25),
    # More of these is the better copy.
    ("#% increased Charges gained", (38, 30, 40), 0.8),
    ("#% of Damage taken Recouped as Life", (25, 5, 30), 0.8),
    ("#% reduced Charges per use", (28, 20, 30), 0.8),
])
def test_a_drawback_is_best_at_its_lowest(text, rolled, share):
    copied = text.replace("#", str(rolled[0]))
    assert roll_percentiles_from_item({"modRanges": {copied: rolled}}) == [pytest.approx(share)]


def test_the_mean_roll_needs_a_roll():
    template = {"explicit_mods": ["+(0-10) to maximum Life", "+(0-10) to Strength"]}
    assert roll_score(["+10 to maximum Life", "+5 to Strength"], template) == 0.75
    assert roll_score([], template) is None


def test_rolls_read_off_the_item_itself():
    item = {"modRanges": {"a": (30, 20, 60), "b": (90, 20, 60), "c": (5, 5, 5),
                          "d": (10, 20, 60)}}
    assert roll_percentiles_from_item(item) == [0.25, 1.0, 0.0]
    assert roll_score_from_item(item) == pytest.approx(1.25 / 3)
    assert roll_score_from_item({"modRanges": {"c": (5, 5, 5)}}) is None
    assert roll_score_from_item({}) is None
