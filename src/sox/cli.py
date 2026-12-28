"""Command line entry point.

    sox price          price the item text on stdin (paste, then Ctrl-D)
    sox price -f FILE  price every item in a file, separated by blank lines
    sox leagues        show the current league and the divine rate
"""

from __future__ import annotations

import argparse
import sys
import _thread
import threading
from dataclasses import replace
from pathlib import Path

import httpx

from sox import clipboard, itemtext, report, watch as watch_ui
from sox.cache import Cache
from sox.config import DEFAULT_CONFIG_PATH, load_config
from sox.ggg.governor import RateGovernor
from sox.ggg.pace import PaceFile
from sox.ggg.session import GGGError, GGGSession, SearchDown
from sox.ggg.exchange import ExchangeClient
from sox.ggg.trade import TradeClient
from sox.net import http_client
from sox.scout import REFRESH_SNAPSHOT_S, STALE_SNAPSHOT_S, LiveFills, ScoutClient, Snapshot
from sox.valuation import candidates
from sox.valuation.allowlists import load_bases, load_mods, load_notables, load_uniques
from sox.valuation.classify import ItemClass, classify, display_name
from sox.valuation.exchange_pricer import exchange_rates, price_by_exchange
from sox.valuation.index_pricer import index_key, index_price_for
from sox.valuation.mods import build_index, unlisted_mods
from sox.valuation.rolls import (
    roll_percentiles,
    roll_percentiles_from_item,
    roll_score,
    roll_score_from_item,
)
from sox.valuation.categories import category_for
from sox.valuation.query import explain_query, explain_selection
from sox.valuation.waystones import (
    loot_score,
    sale_searches,
    sale_texts,
    waystone_stat_texts,
    waystone_tier,
)
from sox.valuation.trade_pricer import price_by_search
from sox.valuation.unidentified import RUNGS, is_unidentified
from sox.valuation.worth import estimate

ITEM_SEPARATOR = "\n\n"

# How long an item may take before the feed says it is working on it.
SLOW_SEARCH_SECONDS = 0.6


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sox", description="PoE2 item pricer")
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--hardcore", action="store_true",
                        help="read the hardcore league instead of softcore")
    sub = parser.add_subparsers(dest="command", required=True)

    price = sub.add_parser("price", help="price item text (Ctrl+C in game, then paste)")
    price.add_argument("-f", "--file", type=Path, help="file of item texts, blank-line separated")
    price.add_argument("--no-trade", action="store_true", help="index only; no trade calls")
    price.add_argument("--force", action="store_true",
                       help="search even items scored as not worth it")

    watcher = sub.add_parser("watch", help="live-price every item you copy")
    watcher.add_argument("--poll", type=int, default=400,
                         help="clipboard poll interval in milliseconds")
    watcher.add_argument("--no-trade", action="store_true",
                         help="index only; no trade calls")
    watcher.add_argument("--force", action="store_true",
                         help="search even items scored as not worth it")

    sub.add_parser("leagues", help="show the current league and divine rate")
    return parser


def _read_items(path: Path | None) -> list[str]:
    raw = path.read_text() if path else sys.stdin.read()
    blocks = [b.strip() for b in raw.split(ITEM_SEPARATOR)]
    return [b for b in blocks if "Item Class:" in b or "Rarity:" in b]


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    cfg = load_config(args.config)
    if getattr(args, "force", False):
        cfg = replace(cfg, force=True)

    # Before anything touches the network: whatever is on the clipboard when
    # the feed opens counts as stale, so opening it last drops the items
    # copied while the prices load.
    feed = None
    if args.command == "watch":
        feed = clipboard.listen(args.poll)
        print(watch_ui.waiting("loading prices; anything you copy now is "
                               "priced once they are in"), flush=True)

    cache = Cache(cfg.cache_path)
    scout = ScoutClient(http_client(), cache, cfg.user_agent)

    try:
        hardcore = args.hardcore or cfg.hardcore
        league = scout.league(cfg.league, hardcore=hardcore)
        if args.command == "leagues":
            label = "league (config)" if cfg.league else "current league "
            print(f"{label}: {league.value} ({league.short})")
            print(f"1 divine       : {league.divine_price_ex:,.1f} exalted")
            # Two leagues have run at once; the first listed is a guess, and
            # the clipboard never says which one an item came from.
            current = scout.current_leagues(hardcore=hardcore)
            if len(current) > 1:
                print(f"current        : {', '.join(current)} — "
                      f"set league in {args.config or DEFAULT_CONFIG_PATH} to choose")
            return 0

        if args.command == "watch":
            return run_watch(args, cfg, cache, scout, league, feed)

        blocks = _read_items(args.file)
        if not blocks:
            print("error: no item text found. Copy an item in game with Ctrl+C, "
                  "then paste it here.", file=sys.stderr)
            return 2

        index = scout.prices(league.short)
        rates = scout.currency_rates(index)
        listed = load_mods()
        base_rules, unique_rules = load_bases(), load_uniques()
        notables = load_notables()

        trade = exchange = None
        if not args.no_trade:
            def announce(seconds: float, reason: str) -> None:
                print(f"… waiting {seconds:.0f}s ({reason})", file=sys.stderr, flush=True)

            session = _ggg_session(cfg, announce)
            trade = TradeClient(session, cache, league.value)
            exchange = ExchangeClient(session, cache, league.value)
            fills = scout.exchange_fills(league.short)
            rates = exchange_rates(exchange, rates, fills=fills)
        else:
            fills = {}
        mod_index = _mod_index(listed, trade)

        for n, block in enumerate(blocks):
            if n:
                print()
            print(price_one(block, index, rates, mod_index, base_rules,
                            unique_rules, notables, trade, cache, cfg, exchange,
                            fills))
        return 0
    except (GGGError, httpx.HTTPError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        cache.close()


def _identity_fields(item) -> dict:
    """The game's own label and the trade category we search it under.

    More use than the internal pricing path: the category is what a search
    actually queries, and a wrong one silently returns the wrong market.
    """
    return {"item_class_name": item.get("itemClass") or "",
            "category": category_for(item)}


def _coherence_fields(item, mod_index) -> dict:
    group, count, bonus = candidates.coherence_of(item, mod_index)
    return {"coherence_group": group, "coherence_count": count,
            "coherence_bonus": bonus}


def _best_roll(item, entry) -> float | None:
    """The item's strongest roll, preferring its own advanced descriptions.

    Those carry the range on the same line as the value, so nothing can
    misalign; the index template has to be matched by text.
    """
    percentiles = roll_percentiles_from_item(item)
    if not percentiles and entry is not None:
        percentiles = roll_percentiles(candidates.item_mods(item), entry.metadata)
    return max(percentiles) if percentiles else None


def wants_search(verdict, entry, item, force: bool = False) -> bool:
    """Whether to spend a search on this item.

    Coherence decides WHICH stats to search on, and is reported so you can
    judge the answer — but it no longer decides WHETHER to search. Anything
    the index cannot price gets searched, so copying an item always produces
    a number rather than a verdict about the item's quality.
    """
    if force or verdict.should_search:
        return True
    return entry is None and category_for(item) is not None


def _stop_on_eof(stop: threading.Event) -> None:
    """Set `stop` when stdin reaches EOF, i.e. the user pressed Ctrl-D.

    The watch loop blocks polling the clipboard and never reads stdin, so EOF
    has to be waited on separately and then interrupt the main thread to break
    it out of the poll.
    """
    try:
        while sys.stdin.readline():
            pass
    except (ValueError, OSError):
        return
    stop.set()
    _thread.interrupt_main()


def _ggg_session(cfg, announce) -> GGGSession:
    """One session for search, fetch and exchange alike.

    Each endpoint answers its own limit policy — search 5:10:60, fetch
    12:4:10, exchange 5:15:60 — and the session pacing them with one
    governor per endpoint is what keeps a fetch from spending a search.
    The governor's name is what the wait line prints. What each has used is
    kept beside the cache, so this run starts where the last one stopped.
    """
    pace = PaceFile(cfg.cache_path.with_name("pace.json"))
    return GGGSession(lambda name: RateGovernor(on_wait=announce, name=name, store=pace),
                      http_client(), cfg.user_agent)


def _mod_index(listed, trade: TradeClient | None):
    """Every mod the trade table knows, with the allowlist's weights on the
    ones it names. Without a trade client nothing is searched, so the
    allowlist alone — it still scores."""
    if trade is None:
        return build_index(listed)
    return build_index(listed + unlisted_mods(trade.stats(), listed))


def _warn_if_stale(fills: LiveFills) -> None:
    """Said when a stale snapshot comes into use — at startup, or when a
    refresh lands one. The pricer sets stale fills aside on its own."""
    age = fills.age()
    if age is not None and age >= STALE_SNAPSHOT_S:
        print(watch_ui.stale_snapshot(age), flush=True)


def run_watch(args, cfg, cache, scout, league, feed=None) -> int:
    """Price every item copied to the clipboard, until Ctrl-D. `feed` is a
    clipboard already being listened to; without one the loop opens its own."""
    index = scout.prices(league.short)
    index_rates = scout.currency_rates(index)
    rates = index_rates
    listed = load_mods()
    base_rules, unique_rules = load_bases(), load_uniques()
    notables = load_notables()

    trade = exchange = session = None
    if not args.no_trade:
        def announce(seconds: float, reason: str) -> None:
            print(watch_ui.waiting_on_limit(seconds, reason), flush=True)

        session = _ggg_session(cfg, announce)
        trade = TradeClient(session, cache, league.value)
        exchange = ExchangeClient(session, cache, league.value)
        # The session starts on the snapshot the cache last held and asks
        # poe2scout for this hour's behind it, and every hour after; the
        # loop takes each answer between items and reprices the rates that
        # hang off it.
        fills = LiveFills(scout.cached_fills(league.short))
        fills.refresh(lambda: scout.exchange_fills(league.short, refresh=True),
                      every=REFRESH_SNAPSHOT_S)
        rates = exchange_rates(exchange, index_rates, fills=fills)
    else:
        fills = LiveFills(Snapshot({}, None))
    mod_index = _mod_index(listed, trade)

    divine_ex = rates.get("divine") or league.divine_price_ex
    print(watch_ui.banner(league.value, divine_ex,
                          clipboard.describe_backend()), flush=True)
    _warn_if_stale(fills)
    stats = watch_ui.Session()

    # Ctrl+C is how you copy an item in game. Hitting it with the terminal
    # focused instead of the game is a slip that used to end the session, so
    # Ctrl-D stops instead and Ctrl+C only says so. Without a tty there is no
    # Ctrl-D to press, so there Ctrl+C must still work or nothing does.
    stop = threading.Event()
    interactive = sys.stdin.isatty()
    if interactive:
        threading.Thread(target=_stop_on_eof, args=(stop,), daemon=True).start()

    while True:
        try:
            for text in feed or clipboard.watch(args.poll):
                if not clipboard.looks_like_item(text):
                    continue

                # Acknowledge the item before doing any network work. Deciding
                # whether a search is needed costs nothing, so the header can say
                # which is coming.
                try:
                    item = itemtext.parse(text)
                except ValueError:
                    continue
                name = display_name(item)
                if item.get("name"):
                    name = f"{name}  [{item.get('baseType')}]"
                # The session total lists the plain name; the screen gets the
                # title in its rarity colour, the same one the report prints.
                title = report.title(item)
                entry_ = index_price_for(item, index)
                verdict = candidates.assess(item, entry_, mod_index, base_rules, unique_rules)
                searching = wants_search(verdict, entry_, item,
                                         force=getattr(cfg, "force", False)) \
                    and trade is not None

                # Most items resolve in one search and print immediately, so
                # announcing "searching…" up front is noise. It earns its place
                # only when the wait is real — a rate-limit block or a walk down
                # the widening ladder — so a timer prints it and is cancelled if
                # the result arrives first.
                announced = threading.Event()

                def announce_slow(item_name: str = title) -> None:
                    announced.set()
                    print(watch_ui.detected(item_name, "searching…"), flush=True)

                timer = threading.Timer(SLOW_SEARCH_SECONDS, announce_slow)
                timer.daemon = True
                if searching:
                    timer.start()

                if fills.take_update():
                    rates = exchange_rates(exchange, index_rates, fills=fills)
                    divine_ex = rates.get("divine") or divine_ex
                    print(watch_ui.waiting(f"exchange fills refreshed — 1 div = "
                                           f"{divine_ex:.0f} ex"), flush=True)
                    _warn_if_stale(fills)

                try:
                    priced = _price_item(item, index, rates, mod_index, base_rules,
                                         unique_rules, notables, trade, cache, cfg,
                                         exchange, fills)
                except (GGGError, httpx.HTTPError) as exc:
                    # One bad lookup must not end the session; the next copy retries.
                    timer.cancel()
                    print(watch_ui.error(f"{type(exc).__name__}: {exc}"), flush=True)
                    continue
                except Exception as exc:  # noqa: BLE001 - the feed must survive
                    timer.cancel()
                    print(watch_ui.error(f"unexpected {type(exc).__name__}: {exc}"),
                          flush=True)
                    continue
                timer.cancel()

                body = report.render(item, priced, rates)
                stats.record(name, priced.counted_ex, priced.searches_used,
                             junk=priced.tag == "junk")
                if announced.is_set():
                    # The header is already on screen; only the detail is left.
                    print(watch_ui.body_lines(body), flush=True)
                else:
                    print(watch_ui.entry(body), flush=True)
                print(watch_ui.status(stats, divine_ex, _budget(session),
                                      down=_down(session)), flush=True)
        except KeyboardInterrupt:
            if stop.is_set() or not interactive:
                break
            # A slip of the copy key. The generator died with the exception, so
            # the loop restarts — skipping whatever is on the clipboard now, which
            # is either already priced or was never an item.
            feed = None
            print()
            print(watch_ui.interrupted_hint(), flush=True)
            continue
        break

    print()
    print(watch_ui.status(stats, divine_ex, _budget(session), down=_down(session)))
    return 0


def _budget(session: GGGSession | None):
    """The search budget for the status line; None with --no-trade."""
    return session.budget("search") if session else None


def _down(session: GGGSession | None) -> float:
    """Seconds of search lockout for the status line; 0 with --no-trade."""
    return session.down("search") if session else 0.0


def price_one(block, index, rates, mod_index, base_rules, unique_rules,
              notables, trade, cache, cfg, exchange=None, fills=None) -> str:
    item = itemtext.parse(block)
    priced = _price_item(item, index, rates, mod_index, base_rules,
                         unique_rules, notables, trade, cache, cfg, exchange,
                         fills)
    return report.render(item, priced, rates)


def _price_item(item, index, rates, mod_index, base_rules, unique_rules,
                notables, trade, cache, cfg, exchange=None,
                fills=None) -> report.PricedItem:
    """One item priced off every source it has, whichever are up.

    The exchange bucket locks out exactly as the search one does — its 429
    hands out a minute — and live that refusal escaped the item entirely:
    "ERROR   SearchDown: locked out for 61s" for an omen the index priced
    fine. A refused book is set aside like a refused search: the item is
    priced off what is left, and the report says the exchange was down. The
    books are still asked, since a cached one answers under any lockout —
    the cache is read before the session is.
    """
    refused = 0.0

    def book(name: str):
        nonlocal refused
        try:
            return price_by_exchange(name, exchange, rates.get("divine"), fills=fills)
        except SearchDown as exc:
            refused = exc.seconds
            return None

    priced = _price(item, index, rates, mod_index, base_rules, unique_rules,
                    notables, trade, cache, cfg, exchange, book)
    return replace(priced, exchange_down=refused) if refused else priced


def _price_unidentified(item, item_class, verdict, trade, cache, rates,
                        cfg) -> report.PricedItem | None:
    """Priced against the other unidentified copies of its base; None when the
    trade site has no category to ask under."""
    category = category_for(item)
    if category is None:
        return None
    result = price_by_search(item, category, {}, {}, trade, cache, rates,
                             status=cfg.status, max_searches=cfg.max_searches,
                             true_low=category == "map.waystone")
    priced = result.ceiling_ex is not None
    # Nothing found, so the report states the widest question that was asked.
    rung = result.relax_used if priced else len(RUNGS) - 1
    return report.PricedItem(
        name=display_name(item), item_class=item_class,
        price_ex=result.ceiling_ex, source="trade" if priced else "unpriced",
        tag=result.tag if priced else "unpriced:not-traded-unidentified",
        reason=verdict.reason, listings=result.listings, matches=result.matches,
        median_ex=result.median_ex, p25_ex=result.p25_ex,
        confidence=result.confidence, skewed=result.skewed,
        relax_used=result.relax_used, rungs=result.rungs,
        searches_used=result.searches_used, from_cache=result.from_cache,
        query_stats=tuple(explain_query(item, {}, {}, relax=rung)),
        **_identity_fields(item),
    )


def _price(item, index, rates, mod_index, base_rules, unique_rules,
           notables, trade, cache, cfg, exchange, book) -> report.PricedItem:
    """`book(name)` is the exchange read, or None when it is refused."""
    item_class = classify(item)
    entry = index_price_for(item, index)

    verdict = candidates.assess(item, entry, mod_index, base_rules, unique_rules)

    # A waystone is searched to SELL: when it is worth running (RUN_LOOT up),
    # so the report can say which pays more, and when one total sits at its
    # market cliff, where the stone looks good, is not, and still sells. Any
    # other is the tier's commodity: its search caps at 10,000 matches and the
    # bulk book holds thousands. A sixteen is searched whatever it scores: its
    # bulk book is one AFK account's wall at 1 ex under a 99-ex search floor.
    loot = loot_score(item)
    asks = sale_searches(item)     # the totals to search on, best question first
    selling = sale_texts(item)     # the totals that sell a stone not worth running
    worth = estimate(item, divine_ex=rates.get("divine"))  # a rare's mods, priced
    sixteen = waystone_tier(item) == 16
    # A lockout longer than a minute: nothing is queued behind it. Every
    # item is priced with what is left — the index, the book, the loot
    # score — and the report says the search was down.
    search_down = float(getattr(trade, "down", lambda: 0.0)()) if trade is not None else 0.0
    if is_unidentified(item) and trade is not None and not search_down:
        try:
            found = _price_unidentified(item, item_class, verdict, trade, cache,
                                        rates, cfg)
        except SearchDown as exc:
            found, search_down = None, exc.seconds
        # A waystone nobody lists unidentified still has its tier's book, except
        # a sixteen, whose book is bait.
        if found is not None and (found.price_ex is not None or sixteen
                                  or category_for(item) != "map.waystone"):
            return found
    if category_for(item) == "map.waystone" and (search_down or not (asks or sixteen)):
        bulk = None
        if exchange is not None and item.get("baseType") and not sixteen:
            bulk = book(item["baseType"])
        if bulk is None:
            return report.PricedItem(
                name=display_name(item), item_class=item_class, price_ex=None,
                source="unpriced", tag="unpriced:no-book", reason=verdict.reason,
                loot=loot_score(item),
                search_down=search_down, **_identity_fields(item),
            )
        return report.PricedItem(
            name=display_name(item), item_class=item_class,
            price_ex=bulk.price_ex, source="exchange", tag="waystone",
            reason=verdict.reason, offers=bulk.offers, stock=bulk.stock,
            ask_ex=bulk.ask_ex, bid_ex=bulk.bid_ex, quoted=bulk.quoted,
            traded_ex=bulk.traded_ex, loot=loot_score(item),
            search_down=search_down,
            **_identity_fields(item),
        )

    # An item the exchange lists by name is a commodity, and the bulk book
    # is its market: a plain Breachstone searched clean matched zero trade
    # listings and was reported "above market — may be the good one",
    # advice written for gear. The ids are one cached call (a week's TTL),
    # so the name test costs nothing. Waystones stay out: their block above
    # already chose the book, and a sale-cliff stone or a sixteen is
    # searched to sell on purpose. A rolled magic or rare never matches —
    # its baseType is the affixed line, and the exchange names plain units.
    if (exchange is not None and category_for(item) != "map.waystone"
            and index_key(item) in exchange.ids()):
        bulk = book(index_key(item))
        if bulk is not None:
            return report.PricedItem(
                name=display_name(item), item_class=item_class,
                price_ex=bulk.price_ex, source="exchange", tag=None,
                reason=verdict.reason, offers=bulk.offers, stock=bulk.stock,
                ask_ex=bulk.ask_ex, bid_ex=bulk.bid_ex, quoted=bulk.quoted,
                traded_ex=bulk.traded_ex, **_identity_fields(item),
            )

    if wants_search(verdict, entry, item, force=getattr(cfg, "force", False)) \
            and trade is not None and not search_down:
        category = category_for(item)
        if category:
            result, only, spent = None, None, 0
            try:
                for question in asks or (None,):
                    result = price_by_search(
                        item, category, mod_index, notables, trade, cache, rates,
                        status=cfg.status, max_searches=cfg.max_searches,
                        only=question, base_only=worth is None,
                    )
                    only, spent = question, spent + result.searches_used
                    if result.ceiling_ex is not None:
                        break
            except SearchDown as exc:
                # Locked out mid-ladder: this item and the next ones are
                # priced without the search until it lapses.
                search_down = exc.seconds
            if result is not None:
                # A stone whose searches found nothing at least as good is
                # above what is listed — worth knowing — but it is still at
                # least its tier. For a fifteen the book by
                # tier is that floor; for a sixteen the book is bait, and the
                # floor is one more search on the tier alone.
                if (category == "map.waystone" and result.ceiling_ex is None
                        and item.get("baseType")):
                    if sixteen:
                        floor = None
                        try:
                            floor = price_by_search(
                                item, category, mod_index, notables, trade, cache,
                                rates, status=cfg.status, max_searches=1, only=(),
                                true_low=True,
                            )
                        except SearchDown as exc:
                            # What the first search said still stands.
                            search_down = exc.seconds
                        if floor is not None and floor.ceiling_ex is not None:
                            return report.PricedItem(
                                name=display_name(item), item_class=item_class,
                                price_ex=floor.ceiling_ex, source="trade",
                                tag="waystone-floor", reason=verdict.reason,
                                listings=floor.listings, matches=floor.matches,
                                median_ex=floor.median_ex, p25_ex=floor.p25_ex,
                                confidence=floor.confidence, skewed=floor.skewed,
                                searches_used=spent + floor.searches_used,
                                from_cache=floor.from_cache,
                                loot=loot, sale=selling,
                                map_stats=tuple(waystone_stat_texts(item, category, only=())),
                                **_identity_fields(item),
                            )
                    elif exchange is not None:
                        bulk = book(item["baseType"])
                        if bulk is not None:
                            return report.PricedItem(
                                name=display_name(item), item_class=item_class,
                                price_ex=bulk.price_ex, source="exchange",
                                tag="waystone-floor", reason=verdict.reason,
                                offers=bulk.offers, stock=bulk.stock,
                                ask_ex=bulk.ask_ex, bid_ex=bulk.bid_ex,
                                quoted=bulk.quoted, traded_ex=bulk.traded_ex,
                                loot=loot, sale=selling, search_down=search_down,
                                map_stats=tuple(waystone_stat_texts(item, category, only=only)),
                                **_identity_fields(item),
                            )
                # Past the cap the engine sorts only a kept sample — measured
                # live, tier 15+ alone floored at 3 ex while its own subsets
                # floored at 1 ex and at 1 transmute — so the low is noise. A
                # search that caps has described a commodity, and a commodity's
                # market is its bulk book: Waystone (Tier 15) held 6,957 online
                # units against the sample's ten. Gear never has a book, so this
                # reroutes nothing else.
                # A sixteen keeps the sample: its book is the bait above.
                if (result.matches >= report.SEARCH_CAP and exchange is not None
                        and item.get("baseType") and not sixteen):
                    bulk = book(item["baseType"])
                    if bulk is not None:
                        return report.PricedItem(
                            name=display_name(item), item_class=item_class,
                            price_ex=bulk.price_ex, source="exchange",
                            tag="capped-search", reason=verdict.reason,
                            offers=bulk.offers, stock=bulk.stock,
                            ask_ex=bulk.ask_ex, bid_ex=bulk.bid_ex,
                            quoted=bulk.quoted, traded_ex=bulk.traded_ex,
                            loot=loot,
                        )
                # Explain the rung that actually produced the price, not rung 0.
                group, stats = explain_selection(item, mod_index, notables,
                                                 relax=result.relax_used)
                return report.PricedItem(
                    name=display_name(item), item_class=item_class,
                    price_ex=result.ceiling_ex,
                    source="trade" if result.ceiling_ex is not None else "unpriced",
                    tag=result.tag, reason=verdict.reason, listings=result.listings,
                    matches=result.matches, rune_inflated=result.rune_inflated,
                    score=verdict.score,
                    breakdown=tuple(candidates.score_rows(item, mod_index, base_rules)),
                    **_coherence_fields(item, mod_index), **_identity_fields(item),
                    median_ex=result.median_ex, p25_ex=result.p25_ex,
                    confidence=result.confidence, skewed=result.skewed,
                    relax_used=result.relax_used, rungs=result.rungs,
                    searches_used=spent, from_cache=result.from_cache,
                    searched_group=group, searched_stats=stats,
                    sale=selling,
                    query_stats=tuple(explain_query(item, mod_index, notables,
                                                    relax=result.relax_used)),
                    unsearched=tuple(candidates.unsearched_rows(
                        item, mod_index, notables, relax=result.relax_used)),
                    map_stats=tuple(waystone_stat_texts(item, category, only=only)),
                    loot=loot, worth=worth, search_down=search_down,
                )

    # The exchange answers first: the game's own fills when the item traded
    # enough, the online books behind them. It carries only what trades in
    # bulk — currency, runes, essences, omens, fragments, gems, waystones —
    # and returns nothing for gear, so the index still prices everything
    # else. Currency never reaches the trade search, so this is the only
    # cross-check the index gets: chaos sat indexed at 17.6 ex against a
    # book that says 32.5.
    if exchange is not None:
        bulk = book(index_key(item))
        if bulk is not None:
            return report.PricedItem(
                name=display_name(item), item_class=item_class,
                price_ex=bulk.price_ex, source="exchange", tag=None,
                reason=verdict.reason, offers=bulk.offers, stock=bulk.stock,
                ask_ex=bulk.ask_ex, bid_ex=bulk.bid_ex, quoted=bulk.quoted,
                traded_ex=bulk.traded_ex,
            )

    if entry is not None:
        # Free to compute from the item's own advanced descriptions, and it is
        # what tells you whether the index's single number describes YOUR copy.
        roll_pct = roll_score_from_item(item)
        if roll_pct is None:
            roll_pct = roll_score(candidates.item_mods(item), entry.metadata)
        return report.PricedItem(
            name=display_name(item), item_class=item_class, price_ex=entry.price_ex,
            source="index", tag=None, reason=verdict.reason, quantity=entry.quantity,
            roll_pct=roll_pct,
            best_roll_pct=_best_roll(item, entry),
        )

    if item_class is ItemClass.UNKNOWN:
        tag = "unpriced:unknown-class"
    elif category_for(item) is None:
        # Said plainly, because it is fixable and nothing else here is. The
        # item is priceable, the search simply has no category to ask under —
        # and "no-index" read as a fact about the market rather than a gap in
        # a table in this repo.
        tag = f"unpriced:no-category:{item.get('itemClass') or item_class}"
    elif worth is not None:
        # Never junk, however low the score: a rare the score passed over asks
        # about as much as one it liked at the same mods price (1,886 of them,
        # 2026-12-26), and "JUNK" under "about 67 ex" said two things at once.
        tag = "unpriced:search-down" if search_down else "mods-only"
    elif is_unidentified(item):
        # No mod is known, so the score is nought and "junk" would be a verdict
        # on an item nobody has seen.
        tag = "unpriced:search-down" if search_down else "unpriced:unidentified"
    elif not verdict.should_search:
        # Scored too low to be worth one of a limited number of searches.
        # Called junk rather than unpriced: "unpriced" reads as a failure,
        # when the tool in fact reached a confident verdict about the item.
        tag = "junk"
    elif search_down:
        # Not queued behind the lockout: priced with what is left, and the
        # report says the search was down rather than that nothing matched.
        tag = "unpriced:search-down"
    else:
        tag = "unpriced:no-index"
    return report.PricedItem(
        name=display_name(item), item_class=item_class, price_ex=None,
        source="unpriced", tag=tag, reason=verdict.reason, score=verdict.score,
        breakdown=tuple(candidates.score_rows(item, mod_index, base_rules)),
        search_down=search_down, worth=worth,
        **_coherence_fields(item, mod_index), **_identity_fields(item),
    )


if __name__ == "__main__":
    raise SystemExit(main())
