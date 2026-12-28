"""The totals the site adds up: what feeds them, and what must not."""

from pathlib import Path

from sox import itemtext
from sox.valuation import candidates
from sox.valuation.allowlists import load_bases, load_mods, load_notables
from sox.valuation.categories import category_for
from sox.valuation.mods import build_index
from sox.valuation.query import build_query

FIXTURES = Path(__file__).parent / "fixtures" / "items"
MODS = build_index(load_mods())
NOTABLES = load_notables()
BASES = load_bases()


def load(name):
    return itemtext.parse((FIXTURES / f"{name}.txt").read_text())


def _stat_ids(query):
    """Every stat id the query asks for, and-filters and or-groups alike."""
    out = []
    for group in query["query"]["stats"]:
        out += [f["id"] for f in group["filters"]]
    return out


def test_an_implicit_folded_into_a_pseudo_is_not_searched_twice():
    """Resistances go to the pseudo total, which is group-independent and
    needs no implicit twin — so the implicit must not also appear alone."""
    item = itemtext.parse(
        "Item Class: Amulets\nRarity: Rare\nX\nGold Amulet\n"
        "--------\nItem Level: 82\n--------\n"
        "{ Implicit Modifier }\n+18(15-20)% to Fire Resistance\n"
        "--------\n"
        "{ Suffix Modifier }\n+31(26-35)% to Lightning Resistance\n"
    )
    ids = [f["id"] for g in build_query(item, category_for(item), MODS, NOTABLES)[
        "query"]["stats"] for f in g["filters"]]
    assert "pseudo.pseudo_total_elemental_resistance" in ids
    assert not any(i.startswith("implicit.") for i in ids), \
        "the pseudo already carries it"


def test_a_mod_folded_into_a_pseudo_total_says_so():
    """The row has to name the filter the query actually sent.

    +121 to maximum Life is searched as pseudo_total_life, not under its own
    stat id, and a row reading only "(defence)" described a stat filter that
    is not in the query.
    """
    item = load("SpiritLifeChest")
    tags = {text: tag for text, _weight, tag in candidates.score_rows(item, MODS, BASES)}
    # Generic value no longer elects the buyer, so "defence" is not the
    # item's archetype — but the fold into the pseudo total still shows.
    assert tags["+121 to maximum Life"] == "pseudo"
    assert tags["+24% to Cold Resistance"] == "pseudo"
    assert tags["+61 to Spirit"] == ""
    # An equipment filter still substitutes rather than adds — the mod's own
    # identity is dissolved into the item's displayed total.
    assert tags["+40 to Armour"] == "filter"


def test_a_pseudo_fed_implicit_reads_as_part_of_the_total():
    """The ring's implicit chaos res is summed into the pseudo total.

    Its breakdown row said "(implicit)" alone, which reads as a separate
    implicit filter the query does not contain.
    """
    from sox.valuation.candidates import score_rows

    rows = {text: tag for text, _, tag in
            score_rows(load("MinionRing"), MODS, load_bases())}
    assert rows["+13% to Chaos Resistance"] == "implicit, pseudo"


def test_a_resistance_penalty_is_not_summed_as_resistance():
    """Live, a Rondel of Fragility walked every rung to the bare-name search.

    Its "-30(30-30)% to all Elemental Resistances" was read with the floor at
    +30, so the pseudo total asked for 90 resistance from an item defined by
    LOSING 30. Totals lead the ladder, so the impossible filter survived to
    the last mod rung and all of them returned nothing. The fixture is
    reconstructed from the item's five live query hashes, every one of which
    it reproduces.
    """
    import re

    from sox.valuation.pseudo import pseudo_totals
    from sox.valuation.query import explain_query
    from sox.valuation.rolls import parse_values

    item = load("RondelOfFragility")
    assert pseudo_totals(item, MODS) == [], "a penalty is not a total"
    lines = explain_query(item, MODS, NOTABLES)
    assert "#% to all Elemental Resistances ≥ -30" in lines
    assert not any(line.startswith("total elemental") for line in lines)

    # Without advanced descriptions the value itself has to carry the sign.
    plain = re.sub(r"\((-?\d+)-(-?\d+)\)", "",
                   (FIXTURES / "RondelOfFragility.txt").read_text())
    assert parse_values("-30% to all Elemental Resistances") == [-30.0]
    item = itemtext.parse(plain)
    assert pseudo_totals(item, MODS) == []
    assert "#% to all Elemental Resistances ≥ -30" in explain_query(item, MODS, NOTABLES)


def test_a_minions_resistance_is_not_the_players_total():
    """Woe Nail, live: "Minions have +25% to all Elemental Resistances" was
    summed three times into the ring's elemental total — 89 with the Ruby
    Ring's 20 — and the ring was priced as a 89-resistance minion ring at
    40 divine. A total is the item's own rolls, the lines that open with
    the number; a line that opens with its subject is that subject's."""
    from sox.valuation.pseudo import pseudo_totals

    item = load("MinionResRing")
    totals = {pid: (value, used) for pid, value, used in pseudo_totals(item, MODS)}
    assert totals["pseudo.pseudo_total_elemental_resistance"] == (20, ["+22% to Fire Resistance"])
    # The minion line is still searched, as the minion mod it is.
    ids = _stat_ids(build_query(item, category_for(item), MODS, NOTABLES, relax=0))
    assert "explicit.stat_1423639565" in ids


def test_pseudo_totals_replace_the_mods_that_feed_them():
    """Fire resistance from two mods is one total, not two filters.

    Measured on helmets: single-mod fire res >= 60 returns 871 listings while
    the pseudo total returns 2,128 — the difference is items carrying the
    stat across several mods, which a per-mod filter cannot see.
    """
    from sox.valuation.categories import category_for
    from sox.valuation.pseudo import pseudo_totals
    from sox.valuation.query import build_query

    item = itemtext.parse(
        "Item Class: Helmets\nRarity: Rare\nX\nFreebooter Cap\n"
        "--------\nItem Level: 81\n--------\n"
        "{ Suffix Modifier }\n+31(26-35)% to Fire Resistance\n"
        "{ Suffix Modifier }\n+18(15-20)% to all Elemental Resistances\n"
    )
    totals = dict((pid, value) for pid, value, _ in pseudo_totals(item, MODS))
    # Floor rolls: 26 fire, plus 15 all-elemental counting three times.
    assert totals["pseudo.pseudo_total_elemental_resistance"] == 26 + 15 * 3

    query = build_query(item, category_for(item), MODS, NOTABLES)
    ids = [f["id"] for f in query["query"]["stats"][0]["filters"]]
    assert any(i.startswith("pseudo.") for i in ids)
    assert not any("stat_3372524247" in i for i in ids), "fire mod is in the total"


def test_every_source_the_item_owns_feeds_the_pseudo_total():
    """A buyer filtering on total life does not care where it came from.

    Explicit, desecrated, fractured and the base's implicit all contribute.
    A socketed rune does not: its bonus leaves with the rune.
    """
    from sox.valuation.pseudo import pseudo_totals

    item = itemtext.parse(
        "Item Class: Body Armours\nRarity: Rare\nX\nVaal Cuirass\n"
        "--------\nItem Level: 82\n--------\n"
        "{ Implicit Modifier }\n+20 to maximum Life\n"
        "--------\n"
        "{ Prefix Modifier }\n+96 to maximum Life\n"
        "{ Desecrated Prefix Modifier }\n+40 to maximum Life\n"
        "--------\n"
        "+15 to maximum Life (rune)\n"
    )
    totals = dict((pid, value) for pid, value, _ in pseudo_totals(item, MODS))
    assert totals["pseudo.pseudo_total_life"] == 20 + 96 + 40, "the rune's 15 is excluded"
