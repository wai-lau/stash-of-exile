"""A socketed rune is the buyer's to add, so its bonus counts on neither side."""

from sox import itemtext
from sox.cache import Cache
from sox.ggg.trade import Listing
from sox.valuation.allowlists import load_mods, load_notables
from sox.valuation.categories import category_for
from sox.valuation.mods import build_index
from sox.valuation.trade_pricer import price_by_search

MODS = build_index(load_mods())
NOTABLES = load_notables()
RATES = {"exalted": 1.0, "divine": 320.0}


def _listed(evasion, energy_shield, own_pct, rune_pct):
    """A listing payload in the shape the fetch endpoint returns.

    Game terms arrive wrapped in markup — "[Evasion|Evasion Rating]" renders
    as "Evasion Rating" — and every mod carries its actual roll inline.
    """
    return {
        "properties": [
            {"name": "[Evasion|Evasion Rating]", "values": [[str(evasion), 1]]},
            {"name": "[EnergyShield|Energy Shield]", "values": [[str(energy_shield), 1]]},
        ],
        "explicitMods": [{"description":
                          f"{own_pct}% increased [Evasion] and "
                          "[EnergyShield|Energy Shield]"}],
        "runeMods": ([{"description":
                       f"{rune_pct}% increased [Armour|Armour], [Evasion|Evasion] "
                       "and [EnergyShield|Energy Shield]"}] if rune_pct else []),
    }


def test_a_weapon_dps_drops_its_runes():
    """DPS strips runes, the same as the defences do.

    Both sides come off: the floor is built rune-free here, and
    `meets_without_runes` recomputes each listing rune-free before comparing.
    Stripping only the floor would admit every weapon between our real DPS
    and our stripped one — on one mace that gap was 448 against 482 and the
    cheapest match fell from 1 divine to 29 exalted. That is an argument for
    stripping the listings too, not for keeping our own runes.

    The two items below differ by one 36% rune. 728.5 average damage against
    100% of our own is a 364.25 base; the runed copy divides by 2.36 instead
    of 2 and rebuilds at 2, so 617.4 average and 1278 dps. Both are then
    filed at 20% quality, which these carry none of.
    """
    from sox.valuation.damage import damage_filters

    text = ("Item Class: Crossbows\nRarity: Rare\nX\nSiege Crossbow\n"
            "--------\nPhysical Damage: 414-1,043\nAttacks per Second: 2.07\n"
            "--------\nItem Level: 79\n--------\n"
            "{ Prefix Modifier }\n100(80-120)% increased Physical Damage\n")
    bare = itemtext.parse(text)
    runed = itemtext.parse(text + "--------\n36% increased Physical Damage (rune)\n")
    assert damage_filters(bare)["dps"] == {"min": 1508.0 * 1.2}, "nothing to strip"
    assert damage_filters(runed)["dps"] == {"min": 1278.0 * 1.2}


def test_a_socketed_rune_does_not_inflate_the_equipment_filter():
    """The displayed total includes the rune; the search must not.

    A chest showing 500 ES where 100 of it comes from a socketed rune is a
    400-ES item, and pricing it as a 500-ES item asks for something the
    seller is not selling.
    """
    from sox.valuation.defences import DEFENCE_PROPERTIES, equipment_minimum

    _, flat, percent = DEFENCE_PROPERTIES["Energy Shield"]
    with_rune = itemtext.parse(
        "Item Class: Body Armours\nRarity: Rare\nX\nVaal Cuirass\n"
        "--------\nEnergy Shield: 500\n--------\nItem Level: 82\n--------\n"
        "{ Prefix Modifier }\n+400(380-420) to maximum Energy Shield\n"
        "--------\n+100 to maximum Energy Shield (rune)\n"
    )
    assert with_rune["runeMods"] == ["+100 to maximum Energy Shield"]
    # 500 shown - 400 own - 100 rune = 0 base, rebuilt at the mod's floor roll,
    # then filed at 20% quality like every value the es filter compares against.
    assert equipment_minimum(with_rune, "Energy Shield", flat, percent) == round(380 * 1.2)

    # Without the rune the same item shows 400 and asks for the same floor,
    # which is the point: the rune changes the display, not the item.
    without = itemtext.parse(
        "Item Class: Body Armours\nRarity: Rare\nX\nVaal Cuirass\n"
        "--------\nEnergy Shield: 400\n--------\nItem Level: 82\n--------\n"
        "{ Prefix Modifier }\n+400(380-420) to maximum Energy Shield\n"
    )
    assert equipment_minimum(without, "Energy Shield", flat, percent) == round(380 * 1.2)


def test_a_listing_that_only_meets_our_defences_with_runes_is_not_a_comparable():
    """The buyer sockets their own runes, so a listing propped up by them is a
    worse item wearing our defences.

    Live, all four cheapest matches for a 1294-Evasion Forgotten Warden were
    rune-inflated — 1376 showing, 1260 without — and they set the price.
    """
    from sox.valuation.defences import meets_without_runes, rune_free_defence
    from sox.valuation.defences import DEFENCE_PROPERTIES

    # Both sides filed at 20% quality, which is the unit the filters compare
    # in: the floor the query sent, and the listing recomputed here.
    required = {"ev": {"min": round(1294 * 1.2)}, "es": {"min": round(395 * 1.2)}}

    inflated = _listed(evasion=1376, energy_shield=421, own_pct=292, rune_pct=36)
    _, flat, pct = DEFENCE_PROPERTIES["Evasion Rating"]
    assert round(rune_free_defence(inflated, "Evasion Rating", flat, pct)) == round(1260 * 1.2)
    assert not meets_without_runes(inflated, required)

    # The same defences with no rune behind them clear the floor honestly —
    # and never reach the arithmetic at all, because an item with no rune
    # cannot be rune-inflated and the search already applied every floor.
    genuine = _listed(evasion=1376, energy_shield=421, own_pct=292, rune_pct=0)
    assert meets_without_runes(genuine, required)

    # A rune that is not load-bearing keeps its listing: 1376 shown, and still
    # over the floor once the rune's 6% comes off.
    carried = _listed(evasion=1376, energy_shield=421, own_pct=292, rune_pct=6)
    assert meets_without_runes(carried, {"ev": {"min": round(1000 * 1.2)}})


def test_rune_inflated_listings_are_replaced_not_just_dropped(tmp_path):
    """Dropping them thins the sample, so the pricer reads deeper rather than
    pricing off whatever the first page happened to leave."""
    class Padded:
        def search(self, query):
            return "q1", [f"h{i}" for i in range(40)], 196

        def fetch(self, query_id, hashes):
            out = []
            for h in hashes:
                n = int(h[1:])
                # The first ten are cheap and rune-propped; the rest are real.
                cheap = n < 10
                out.append(Listing(
                    amount=5.0 if cheap else 20.0, currency="divine", account="a",
                    item=_listed(1376, 421, 292, 36 if cheap else 0)))
            return out

    # A unique: its floor is its actual roll, so a rune-propped listing that
    # merely reaches the same displayed number does not clear it.
    item = itemtext.parse(
        "Item Class: Body Armours\nRarity: Unique\nForgotten Warden\n"
        "Primal Markings\n--------\nEvasion Rating: 1376\nEnergy Shield: 421\n"
        "--------\nItem Level: 84\n--------\n"
        "{ Unique Modifier }\n292(200-300)% increased Evasion and Energy Shield\n"
    )
    result = price_by_search(
        item, category_for(item), MODS, NOTABLES, Padded(),
        Cache(tmp_path / "c.sqlite"), RATES,
    )
    assert result.rune_inflated == 10, "the propped-up listings were skipped"
    assert result.listings == 10, "and replaced from deeper in the results"
    assert result.ceiling_ex == 20.0 * 320.0, "the cheap ones set no price"


def test_an_item_with_no_runes_is_never_rune_inflated():
    """29 of the 30 listings dropped as rune-inflated on one pair of boots
    carried no rune at all — they were being recomputed from the shown value
    and compared against a floor filed at 20% quality.

    The search already applied every floor. With no rune there is nothing to
    take off, so there is nothing left to check.
    """
    from sox.valuation.defences import meets_without_runes

    bare = _listed(evasion=1, energy_shield=1, own_pct=0, rune_pct=0)
    assert meets_without_runes(bare, {"ev": {"min": 99999}})
