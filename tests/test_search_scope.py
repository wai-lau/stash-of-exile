"""What kind of item a search is limited to: category, rarity, base and name."""

from pathlib import Path

from sox import itemtext
from sox.valuation import candidates
from sox.valuation.allowlists import load_bases, load_mods, load_notables, load_uniques
from sox.valuation.categories import category_for
from sox.valuation.classify import ItemClass, classify
from sox.valuation.mods import build_index
from sox.valuation.query import build_query

FIXTURES = Path(__file__).parent / "fixtures" / "items"
MODS = build_index(load_mods())
NOTABLES = load_notables()
BASES = load_bases()
UNIQUES = load_uniques()

ITEM = itemtext.parse(
    (Path(__file__).parent / "fixtures" / "items" / "RareItem.txt").read_text()
)


def load(name):
    return itemtext.parse((FIXTURES / f"{name}.txt").read_text())


def _warden_text():
    return Path("tests/fixtures/items/ForgottenWardenTwiceCorrupted.txt").read_text()


def should_search_unique_of(item):
    from sox.valuation.candidates import should_search_unique
    from sox.scout import IndexEntry

    return should_search_unique(item, IndexEntry(
        name="Forgotten Warden", price_ex=9.0, quantity=15162,
        metadata={"explicit_mods": [
            "+(70-100) to Deflection Rating per 50 missing Energy Shield",
            "(200-300)% increased Evasion and Energy Shield",
            "+(20-30) to Dexterity",
            "Companions have (30-50)% increased maximum Life",
            "(10-15)% of Damage from Deflected Hits is taken from "
            "Damageable Companion's Life before you",
        ]}), UNIQUES)


def test_category_comes_from_item_class():
    assert category_for(load("RareItem")) == "weapon.bow"
    assert category_for(load("RareMap")) == "map.waystone"
    assert category_for(load("MegalomaniacJewel")) == "jewel"


def test_endgame_classes_always_search_since_no_index_covers_them():
    for name in ("RareMap", "CharmQuality", "TwoLineOneImplicitItem"):
        item = load(name)
        assert classify(item) is ItemClass.ENDGAME, name
        verdict = candidates.assess(item, None, MODS, BASES, UNIQUES)
        assert verdict.should_search, f"{name} has no index price and must be searched"


def test_uncut_gem_is_a_gem_not_currency():
    """Uncut gems report Rarity: Currency but price as gems, keyed by level."""
    item = load("UncutSkillGem")
    assert classify(item) is ItemClass.GEM
    assert item["gemLevel"] == 19


def test_a_shield_is_searched_among_its_own_type():
    """The clipboard says "Shields" for all three; only the base name tells.

    `armour.shield` is "Any Shield" on the trade site, and it answers with
    foci and bucklers as well.
    """
    def category(base: str) -> str:
        return category_for(itemtext.parse(
            f"Item Class: Shields\nRarity: Rare\nDoom Ward\n{base}\n"
            "--------\nItem Level: 81\n"))

    assert category("Tawhoan Tower Shield") == "armour.towershield"
    assert category("Runeforged Blacksteel Crest Shield") == "armour.crestshield"
    assert category("Grand Targe") == "armour.targe"
    # A name that says none of them still gets a search.
    assert category("Odd Bulwark") == "armour.shield"
    assert {"armour.towershield", "armour.crestshield", "armour.targe"} <= set(
        load_bases().slots)


def test_endgame_families_map_to_a_search_category():
    """An Inscribed Ultimatum came back JUNK with no category at all.

    The endgame Item Class strings are irregular — "Inscribed Ultimatum" is
    its own class — so the base name carries the family instead. 20 items in
    the map group have no index price and reach a price only this way.
    """
    from sox.valuation.categories import category_for

    cases = {
        "Inscribed Ultimatum": "map.ultimatum",
        "Djinn Barya": "map.barya",
        "Test of Will Barya": "map.barya",
        "Breachstone": "map.breachstone",
        "Expedition Logbook": "map.logbook",
        "Primary Calamity Fragment": "map.fragment",
        "Simulacrum": "map.fragment",
        "Waystone (Tier 15)": "map.waystone",
        "Abyss Tablet": "map.tablet",
    }
    for base, expected in cases.items():
        item = {"itemClass": base, "baseType": base}
        assert category_for(item) == expected, base


def test_endgame_families_classify_as_endgame():
    from sox.valuation.classify import ItemClass, classify

    for base in ("Inscribed Ultimatum", "Djinn Barya", "Breachstone",
                 "Expedition Logbook", "Simulacrum", "Waystone (Tier 15)"):
        item = {"itemClass": base, "baseType": base, "frameType": 0}
        assert classify(item) is ItemClass.ENDGAME, base


def test_a_clean_item_does_not_price_against_corrupted_listings():
    """Corruption closes off every further craft, so a corrupted listing is not
    'at least as good' and would drag the cheapest match below our floor."""
    item = itemtext.parse(
        "Item Class: Helmets\nRarity: Rare\nX\nWarded Helm\n"
        "--------\nArmour: 91\n--------\nItem Level: 81\n--------\n"
        "{ Suffix Modifier }\n+31(26-35)% to Lightning Resistance\n"
    )
    misc = build_query(item, category_for(item), MODS, NOTABLES)["query"]["filters"]
    assert misc["misc_filters"]["filters"] == {
        "corrupted": {"option": "false"}, "sanctified": {"option": "false"}
    }

    # Ours is corrupted: once the item has been touched at all the whole
    # market is comparable again, so neither flag is pinned.
    corrupted = itemtext.parse(
        "Item Class: Helmets\nRarity: Rare\nX\nWarded Helm\n"
        "--------\nArmour: 91\n--------\nItem Level: 81\n--------\n"
        "{ Suffix Modifier }\n+31(26-35)% to Lightning Resistance\n"
        "--------\nCorrupted\n"
    )
    assert corrupted["corrupted"] is True
    filters = build_query(corrupted, category_for(corrupted), MODS, NOTABLES)
    assert "misc_filters" not in filters["query"]["filters"]


def test_twice_corrupted_reads_as_corrupted():
    """A twice-corrupted item prints only "Twice Corrupted", never "Corrupted"
    as well, so the plain flag has to be implied.

    Without it the item read as untouched: it escaped the corrupted escalation
    and the search pinned corrupted=No, asking the market for clean copies of
    an item that can never be one.
    """
    item = itemtext.parse(_warden_text())
    assert item["corrupted"] is True and item["twiceCorrupted"] is True

    # Nothing is pinned once ours is touched — not twice_corrupted either. A
    # second corruption is as likely to have ruined the item as improved it.
    filters = build_query(item, category_for(item), MODS, NOTABLES)
    assert "misc_filters" not in filters["query"]["filters"]
    assert should_search_unique_of(item) == "corrupted"


def test_the_search_asks_for_the_rarity_the_item_actually_is():
    """A rare, a magic and a normal of the same base are different goods.

    The normal is bought as a craft base and priced on its ilvl, the magic on
    its two mods and the room to regal it, the rare on its mods. "nonunique"
    spans all three, so each was priced against the others' market.
    """
    base = ("Item Class: Body Armours\nRarity: {rarity}\n{name}\nShrouded Mail\n"
            "--------\nArmour: 178\n--------\nItem Level: 81\n{mods}")
    cases = {
        "Rare": ("Behemoth Cloak",
                 "--------\n{ Suffix Modifier }\n+32(25-35) to Strength\n", "rare"),
        "Normal": ("Shrouded Mail", "", "normal"),
        "Magic": ("Sturdy Shrouded Mail",
                  "--------\n+32(25-35) to Strength\n", "magic"),
    }
    for rarity, (name, mods, expected) in cases.items():
        item = itemtext.parse(base.format(rarity=rarity, name=name, mods=mods))
        types = build_query(item, category_for(item), MODS, NOTABLES)[
            "query"]["filters"]["type_filters"]["filters"]
        assert types["rarity"] == {"option": expected}, rarity


def test_a_normal_or_magic_or_unique_item_is_searched_as_its_base():
    """Without the base pinned the query describes a CATEGORY.

    Measured live on this belt: 5,595 belts matched and the cheapest were a
    Double Belt, a Mail Belt and a Wide Belt at 1 exalted apiece, none of them
    the item in hand. Pinned, the same search matched 4,896 Heavy Belts and
    the cheapest was 14.
    """
    belt = load("NormalHeavyBelt")
    query = build_query(belt, category_for(belt), MODS, NOTABLES)["query"]
    assert query["type"] == "Heavy Belt"


def test_the_base_is_read_out_of_whatever_the_clipboard_calls_it():
    """A magic item wraps its base in affixes and a normal one with quality
    prefixes "Superior", so the longest known base on the line is the base."""
    from sox.valuation.categories import base_type

    assert base_type({"baseType": "Crackling Temple Maul of the Brute"}) == "Temple Maul"
    assert base_type({"baseType": "Superior Divine Crown"}) == "Divine Crown"
    assert base_type({"baseType": "Heavy Belt"}) == "Heavy Belt"
    # Nothing recognised leaves the search on its category rather than pinning
    # a base that was guessed at.
    assert base_type({"baseType": "Sword of Not A Real Thing"}) is None
    assert base_type({}) is None


def test_a_unique_pins_its_base_beside_its_name():
    item = load("UniqueTabletForest")
    query = build_query(item, category_for(item), MODS, NOTABLES)["query"]
    assert (query["name"], query["type"]) == ("Mastered Domain", "Irradiated Tablet")


def test_a_rare_is_not_pinned_to_its_base():
    """A rare is bought on the mods it rolled, and its base is already bounded
    by the requirements, which are searched as a cap — that is what separates
    a Bandit Mace from every one-hander."""
    for name in ("RareItem", "SpiritLifeChest", "MinionRing"):
        item = load(name)
        query = build_query(item, category_for(item), MODS, NOTABLES)["query"]
        assert "type" not in query, name


def test_every_melee_family_the_trade_filters_carry_has_a_class():
    """An unmapped item class cannot be searched at all.

    A rare Alpha Talisman scoring 10 came back unpriced, and the only tell was
    the type row reading "Talismans" with no category after it. A talisman is
    filed under WEAPONS, not accessories.
    """
    from sox.valuation.categories import ITEM_CLASS_CATEGORIES

    talisman = load("RareTalisman")
    assert category_for(talisman) == "weapon.talisman"
    for one_handed, two_handed in (("mace", "mace"), ("sword", "sword"),
                                   ("axe", "axe")):
        assert ITEM_CLASS_CATEGORIES[f"one hand {one_handed}s"] == f"weapon.one{one_handed}"
        assert ITEM_CLASS_CATEGORIES[f"two hand {two_handed}s"] == f"weapon.two{two_handed}"


def test_an_unmapped_class_says_so_rather_than_blaming_the_index(tmp_path):
    """"no-index" reads as a fact about the market. This is a gap in a table
    in this repo, and the item is priceable the moment it is filled."""
    import types

    from sox.cache import Cache
    from sox.pricing import price_item

    rod = itemtext.parse(
        "Item Class: Fishing Rods\nRarity: Rare\nX\nY\n"
        "--------\nItem Level: 80\n--------\n"
        "{ Prefix Modifier }\n+96(90-100) to maximum Life\n"
    )
    assert category_for(rod) is None
    priced = price_item(
        rod, {}, {"exalted": 1.0}, MODS, BASES, UNIQUES, NOTABLES, None,
        Cache(tmp_path / "c.sqlite"),
        types.SimpleNamespace(status="any", max_searches=4, force=False),
    )
    assert priced.tag == "unpriced:no-category:Fishing Rods"


def test_the_query_names_its_rarity_pin():
    """The Oaksworn question: a unique searched by name printed nothing that
    said so, and the reader had to ask what market 603 listings were."""
    from sox.valuation.query import explain_query

    assert explain_query(load("MinionRing"), MODS, NOTABLES)[0] == "rare"

    oaksworn = itemtext.parse(
        "Item Class: Shields\nRarity: Unique\nOaksworn\nSigil Crest Shield\n"
        "--------\nArmour: 379\n--------\nItem Level: 80\n--------\n"
        "{ Unique Modifier }\n+17(13-20)% to Chaos Resistance\n"
    )
    line = explain_query(oaksworn, MODS, NOTABLES)[0]
    assert line == "Oaksworn · unique · Sigil Crest Shield"


def test_requirements_are_capped_not_floored():
    """A requirement is a cost, not a benefit.

    An item demanding less than ours is strictly easier to equip and is a
    comparable; one demanding more is not. It is also what separates a Bandit
    Mace from the whole one-handed mace category.
    """
    from sox.valuation.categories import category_for
    from sox.valuation.query import build_query

    mace = itemtext.parse(
        "Item Class: One Hand Maces\nRarity: Rare\nPain Ram\nBandit Mace\n"
        "--------\nPhysical Damage: 100-211\nAttacks per Second: 1.45\n"
        "--------\nRequires: Level 60, 104 Str\n"
        "--------\nItem Level: 80\n--------\n"
        "{ Suffix Modifier }\n+2 to Level of all Attack Skills\n"
    )
    assert mace["requirements"] == {"lvl": 60, "str": 104}
    filters = build_query(mace, category_for(mace), MODS, NOTABLES)["query"]["filters"]
    # The level requirement is never sent. It follows the mods — a
    # Bloodstone Amulet with Spirit and +1 minion skills was searched at
    # "level ≤ 36" and found nothing at four rungs — and a level nobody
    # is at any more is not a cost anyone pays.
    assert filters["req_filters"]["filters"] == {"str": {"max": 104}}


def test_default_status_is_instant_buyout():
    """Only a listing someone can actually complete is evidence of a price.

    "any" includes listings nobody can buy — a seller who quit the league
    still shows a number, and the cheapest-match ceiling lands on exactly
    those. Not "online" either: PoE2 trade is asynchronous, and filtering to
    online sellers cut one query from 918 listings to 1, which then priced a
    3ex item in the hundreds.
    """
    from sox.config import Config
    from sox.valuation.categories import category_for
    from sox.valuation.query import build_query

    assert Config().status == "securable"
    query = build_query(ITEM, category_for(ITEM), MODS, NOTABLES,
                        status=Config().status)
    assert query["query"]["status"]["option"] == "securable"
