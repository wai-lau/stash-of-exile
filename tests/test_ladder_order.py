"""Which stats a search gives up first, and which it never does.

Every rung drops the filter that says least about the item. Drop the wrong one
and the price is a different item's.
"""

from pathlib import Path

from sox import itemtext
from sox.valuation.allowlists import load_mods, load_notables
from sox.valuation.categories import category_for
from sox.valuation.mods import build_index
from sox.valuation.query import RELAX_STEPS, build_query, explain_selection, query_hash

FIXTURES = Path(__file__).parent / "fixtures" / "items"
MODS = build_index(load_mods())
NOTABLES = load_notables()

CORRUPTION_HOLD = """Item Class: Rings
Rarity: Rare
Corruption Hold
Amethyst Ring
--------
Requirements:
Level: 52
--------
Item Level: 80
--------
+13(7-13)% to Chaos Resistance (implicit)
--------
{ Prefix Modifier "Ghastly" (Tier: 4) }
Minions deal 22(20-24)% increased Damage
{ Prefix Modifier "Sharp" (Tier: 5) }
Adds 9(8-11) to 18(16-19) Physical Damage to Attacks
{ Suffix Modifier "of the Order" (Tier: 3) }
Minions have 37(35-38)% increased Critical Hit Chance
{ Suffix Modifier "of Command" (Tier: 2) }
Minions have 10(9-11)% increased Attack and Cast Speed
{ Suffix Modifier "of the Bastion" (Tier: 6) }
+23(21-25)% to Chaos Resistance
"""


def load(name):
    return itemtext.parse((FIXTURES / f"{name}.txt").read_text())


def _stat_ids(query):
    """Every stat id the query asks for, and-filters and or-groups alike."""
    out = []
    for group in query["query"]["stats"]:
        out += [f["id"] for f in group["filters"]]
    return out


def test_ladder_trims_notables_last_and_eventually_to_one():
    """An exact notable PAIR is often unlisted while one notable is not."""
    item = load("MegalomaniacJewel")
    counts = []
    for step in range(len(RELAX_STEPS)):
        q = build_query(item, category_for(item), MODS, NOTABLES, relax=step)
        counts.append(len(q["query"]["stats"][0]["filters"]))
    assert counts[0] == 2
    assert counts[-1] == 1, "the last rung must drop to a single notable"


def test_the_query_is_capped_by_the_ladder_rung():
    """Constraining on every matched mod returns nothing.

    The rare bow carries fire AND cold AND lightning AND accuracy AND light
    radius; demanding all of them at once describes one item in the world.
    The rung caps how many survive.
    """
    from sox.valuation.query import RELAX_STEPS

    item = load("RareItem")
    for rung, cap in enumerate(RELAX_STEPS):
        query = build_query(item, category_for(item), MODS, NOTABLES, relax=rung)
        sent = len(query["query"]["stats"][0]["filters"])
        assert sent <= cap, f"rung {rung} sent {sent} filters, cap is {cap}"


def test_selection_prefers_synergy_over_raw_weight():
    """The judgement a price-check overlay leaves to the player.

    An amulet carrying both caster and attack mods must be searched as ONE
    archetype; picking the heaviest mods regardless would mix Cast Speed with
    Attack Speed and describe a buyer who does not exist.
    """
    from sox.valuation.mods import matched, select_synergistic

    item = itemtext.parse(
        "Item Class: Amulets\nRarity: Rare\nBrood Collar\nLapis Amulet\n"
        "--------\nItem Level: 82\n--------\n"
        "{ Prefix Modifier }\n+3 to Level of all Spell Skills\n"
        "{ Prefix Modifier }\n25% increased Cast Speed\n"
        "{ Suffix Modifier }\n18% increased Attack Speed\n"
        "{ Suffix Modifier }\n40% increased Spell Damage\n"
    )
    entries = matched(item["explicitMods"], MODS)
    chosen, group = select_synergistic(entries, 3)
    texts = [e.text for e in chosen]

    assert group == "spell"
    assert "#% increased Attack Speed" not in texts, "must not mix buyer pools"
    assert "#% increased Spell Damage" in texts


def test_the_ladder_can_widen_all_the_way_to_no_mods():
    """What is left is still a real search — category, rarity, item level,
    requirements, and the totals in the equipment filters.

    On a weapon those totals are most of the item: DPS and requirements alone
    is how you would search for a mace by hand. Without this rung a weapon
    whose exact mods nobody else rolled came back unpriced while comparable
    maces were listed at 10 divine.
    """
    from sox.valuation.categories import category_for
    from sox.valuation.query import RELAX_STEPS, build_query

    assert RELAX_STEPS[-1] == 0
    mace = itemtext.parse(
        "Item Class: One Hand Maces\nRarity: Rare\nPain Ram\nBandit Mace\n"
        "--------\nPhysical Damage: 100-211\nAttacks per Second: 1.45\n"
        "--------\nRequires: Level 60, 104 Str\n"
        "--------\nItem Level: 80\n--------\n"
        "{ Suffix Modifier }\n+2 to Level of all Attack Skills\n"
    )
    last = build_query(mace, category_for(mace), MODS, NOTABLES,
                       relax=len(RELAX_STEPS) - 1)
    assert last["query"]["stats"][0]["filters"] == [], "no mods left"
    filters = last["query"]["filters"]
    assert filters["equipment_filters"]["filters"]["dps"]["min"] > 0
    assert filters["req_filters"]["filters"] == {"str": {"max": 104}}


def test_the_archetype_survives_every_rung():
    """The archetype orders the whole ladder, so the report names it at every
    rung — read off the item's own mods, not off whichever filters a rung
    kept. Derived per rung, the name vanished exactly where the reader needs
    it most: a minion ring widened down to minion crit alone reported no
    archetype at all."""
    item = itemtext.parse(CORRUPTION_HOLD)
    for step in range(len(RELAX_STEPS)):
        group, _ = explain_selection(item, MODS, NOTABLES, relax=step)
        assert group == "minion", f"rung {step} lost the archetype"


def test_unrelated_mods_drop_before_generic_value():
    """Survival order: identity, archetype mods, anointed notables, generic
    value, unrelated mods last. On this ring the attack mod outlived a 36%
    chaos-res total — but the buyer is a minion build who filters minion
    mods and resistance, and nobody filters attack damage on a minion ring:
    it constrains the comparables while describing no buyer."""
    item = itemtext.parse(CORRUPTION_HOLD)
    # Rung 1 keeps four axes: the minion cluster and the res total. The
    # attack mod is the first thing widening gives up.
    ids = _stat_ids(build_query(item, category_for(item), MODS, NOTABLES, relax=1))
    assert "explicit.stat_3032590688" not in ids, "attack mod must drop first"
    assert "pseudo.pseudo_total_chaos_resistance" in ids
    # Rung 2, three axes: the cluster alone.
    ids = _stat_ids(build_query(item, category_for(item), MODS, NOTABLES, relax=2))
    assert "pseudo.pseudo_total_chaos_resistance" not in ids
    assert len(ids) == 3


def test_every_rung_of_the_ladder_widens_the_query(monkeypatch):
    """An or-group kept outside the cap could not be widened away.

    Rungs 1 and 2 built the identical query, so a search was spent replaying
    the previous one and the ladder arrived a rung late.

    The whole-item rung is exempt: on an item carrying no more stats than the
    next rung's cap it IS that rung, and the pricer skips the repeat rather
    than paying for it. So is what the site's limit does: it takes one mod off
    this chest's second rung, which leaves the third.
    """
    monkeypatch.setattr("sox.valuation.query.COMPLEXITY_LIMIT", 99)
    item = load("SpiritLifeChest")
    seen = [query_hash(build_query(item, category_for(item), MODS, NOTABLES,
                                   relax=step))
            for step in range(1, len(RELAX_STEPS))]
    assert len(set(seen)) == len(seen), "each rung must be a different search"


def test_a_multi_id_mod_takes_one_place_in_the_ladder():
    """Spirit is local on a sceptre and global on an amulet, so it is asked
    for as "at least one of these two ids" — but it is still one mod."""
    item = load("SpiritLifeChest")
    for step, cap in enumerate(RELAX_STEPS):
        query = build_query(item, category_for(item), MODS, NOTABLES, relax=step)
        groups = query["query"]["stats"]
        constraints = len(groups[0]["filters"]) + len(groups) - 1
        assert constraints <= cap, f"rung {step} asked for {constraints} of {cap}"


def test_with_no_cluster_a_total_of_three_rolls_outranks_a_lone_heavier_mod():
    """Onslaught Bond, live: a corrupted belt with 120 life, 109 total
    resistance over four lines, and a weight-2 minion mod the corruption
    enchanted on. No cluster, so rank alone — and the resistance total
    ranked as its heaviest feeder, weight 1, under the minion mod, so rung
    3 kept life + minion: 3,087 belts at 1 ex, when life + resistance was
    1,376 belts from 2 divine. Three rolls or more feeding a total are
    worth one rank more than the heaviest of them."""
    from sox.valuation.pseudo import pseudo_totals

    item = load("TriResMinionBelt")
    totals = {pid: value for pid, value, _ in pseudo_totals(item, MODS)}
    # tier floors, enchant counted
    assert totals["pseudo.pseudo_total_elemental_resistance"] == 107
    two = _stat_ids(build_query(item, category_for(item), MODS, NOTABLES, relax=3))
    assert "pseudo.pseudo_total_life" in two
    assert "pseudo.pseudo_total_elemental_resistance" in two
    assert not any(s.endswith("stat_3742865955") for s in two), \
        "minion command damage, weight 2, single"


def test_with_no_cluster_a_total_ranks_as_its_heaviest_feeder():
    """No cluster: rank alone decides — and a total had none, so it led
    the ladder whatever fed it. On Armageddon Charm two totals of
    weight-1 rolls (72% resistance, 12 intelligence) sat ahead of every
    mod, and rung 3 kept the two of them and dropped +3 minion skills."""
    item = load("EnhancementAmulet")
    minion = "explicit.stat_2162097452"
    for step in range(5):
        query = build_query(item, category_for(item), MODS, NOTABLES, relax=step)
        assert minion in _stat_ids(query), f"rung {step}"
    two = _stat_ids(build_query(item, category_for(item), MODS, NOTABLES, relax=3))
    assert "pseudo.pseudo_total_intelligence" not in two
    # A total of two rolls still beats a single roll of the same weight.
    four = _stat_ids(build_query(item, category_for(item), MODS, NOTABLES, relax=1))
    assert "pseudo.pseudo_total_elemental_resistance" in four
    assert "explicit.stat_803737631" not in four, "+195 accuracy, weight 1, single"


def test_the_first_search_asks_for_the_whole_item():
    """The exact rung describes the item mod for mod; trimming starts after it.

    Opening at a cap of four priced the minion ring as a lesser ring than the
    one in hand: the chaos resistance roll a buyer is also paying for never
    reached the first search, so even a firm sample answered about a
    different item.
    """
    from sox.valuation.query import explain_selection

    ring = itemtext.parse((FIXTURES / "MinionRing.txt").read_text())
    _, whole = explain_selection(ring, MODS, NOTABLES, relax=0)
    _, trimmed = explain_selection(ring, MODS, NOTABLES, relax=1)

    assert len(whole) == 7, "every searchable mod on the ring"
    # The first cap holds exactly the minion cluster: four archetype mods
    # fill it before the generic res total and the unrelated attack mod.
    assert len(trimmed) == RELAX_STEPS[1], "the second rung is the first cap"
    assert set(trimmed) <= set(whole), "widening only ever drops"


def test_widening_drops_the_worst_tier_mod_first():
    """Tier 1 is the best roll, so the highest tier number goes first."""
    from sox.valuation.categories import category_for
    from sox.valuation.query import build_query

    item = itemtext.parse(
        "Item Class: Bows\nRarity: Rare\nTest Bow\nRider Bow\n"
        "--------\nItem Level: 80\n--------\n"
        '{ Prefix Modifier "Best" (Tier: 1) }\nAdds 5(1-5) to 82(62-89) Lightning Damage\n'
        '{ Prefix Modifier "Worst" (Tier: 9) }\nAdds 9(6-9) to 13(10-15) Cold Damage\n'
    )
    narrow = build_query(item, category_for(item), MODS, NOTABLES, relax=4)
    kept = [f["id"] for f in narrow["query"]["stats"][0]["filters"]]
    assert len(kept) == 1
    lightning = MODS[__import__("sox.valuation.mods", fromlist=["x"]).normalize_mod(
        "Adds 5 to 82 Lightning Damage")]
    assert kept[0] == lightning.ids[0], "the tier 1 mod must survive"


def test_cohering_mods_are_searched_first_but_others_are_not_dropped():
    """Every allowlisted mod belongs in the search; coherence sets the order.

    A chaos resistance roll adds value whether or not it serves the item's
    main archetype, so it is only dropped when the ladder narrows.
    """
    from sox.valuation.query import explain_selection

    item = itemtext.parse(
        "Item Class: Amulets\nRarity: Rare\nMixed\nLapis Amulet\n"
        "--------\nItem Level: 82\n--------\n"
        "{ Prefix Modifier }\n+3 to Level of all Spell Skills\n"
        "{ Prefix Modifier }\n25% increased Cast Speed\n"
        "{ Suffix Modifier }\n40% increased Spell Damage\n"
        "{ Suffix Modifier }\n18% increased Attack Speed\n"
    )
    group, stats = explain_selection(item, MODS, NOTABLES, relax=0)
    assert group == "spell"
    assert stats.index("#% increased Cast Speed") < stats.index("#% increased Attack Speed"), \
        "cohering mods come first"

    # At the narrowest rung only the cohering mods survive.
    _, narrow = explain_selection(item, MODS, NOTABLES, relax=3)
    assert "#% increased Attack Speed" not in narrow


def test_notables_outrank_pseudo_totals_and_mods():
    """A notable identifies the item; it must survive the whole ladder."""
    from sox.valuation.categories import category_for
    from sox.valuation.query import RELAX_STEPS, build_query

    from pathlib import Path
    fixtures = Path(__file__).parent / "fixtures" / "items"
    item = itemtext.parse((fixtures / "MegalomaniacJewel.txt").read_text())
    for rung in range(len(RELAX_STEPS)):
        query = build_query(item, category_for(item), MODS, NOTABLES, relax=rung)
        ids = [f["id"] for f in query["query"]["stats"][0]["filters"]]
        assert ids, f"rung {rung} dropped every filter"
        assert all("stat_2954116742" in i for i in ids), "notables must survive"


def test_a_weak_roll_is_dropped_before_a_strong_one():
    """Roll quality decides what survives widening.

    "Adds 6 to 102 Lightning" sits at the 7th percentile of its range and
    says little about the item; the search keeps the strong rolls instead.
    """
    from sox.valuation.query import explain_selection

    item = itemtext.parse(
        "Item Class: Quarterstaves\nRarity: Rare\nX\nBolting Quarterstaff\n"
        "--------\nItem Level: 81\n--------\n"
        "{ Prefix Modifier (Tier: 1) }\nAdds 121(115-125) to 183(175-190) Cold Damage\n"
        "{ Prefix Modifier (Tier: 1) }\nAdds 6(4-40) to 102(95-190) Lightning Damage\n"
        "--------\n98(78-118)% increased Cold Damage (desecrated)\n"
    )
    _, kept = explain_selection(item, MODS, NOTABLES, relax=3)   # rung keeps 2
    assert "Adds # to # Cold Damage" in kept
    assert "#% increased Cold Damage" in kept
    assert "Adds # to # Lightning Damage" not in kept, "the 7th-percentile roll goes first"


def test_weight_leads_the_ranking():
    """A build-defining mod belongs in the query whatever it rolled."""
    from sox.valuation.query import explain_selection

    item = itemtext.parse(
        "Item Class: Helmets\nRarity: Rare\nX\nWarded Helm\n"
        "--------\nArmour: 91\n--------\nItem Level: 81\n--------\n"
        "{ Suffix Modifier }\n+28(20-28) to maximum Mana\n"   # near-max roll, w2
        "--------\n+21(20-30)% of Armour also applies to Elemental Damage (desecrated)\n"
    )  # w3, near-floor roll
    _, stats = explain_selection(item, MODS, NOTABLES, relax=4)   # keeps 1
    assert stats == ["#% of Armour also applies to Elemental Damage"]


def test_the_cluster_decides_which_mods_survive_widening():
    """With no cluster the query is ranked by weight alone, which is how a
    search comes to describe a buyer who does not exist: this ring's chaos
    resistance outranked its minion crit and its minion attack speed."""
    from sox.valuation.query import explain_selection

    ring = itemtext.parse((FIXTURES / "MinionRing.txt").read_text())
    group, stats = explain_selection(ring, MODS, NOTABLES, relax=2)
    assert group == "minion"
    assert all("Minion" in text for text in stats), stats
