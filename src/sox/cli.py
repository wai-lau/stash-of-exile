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
from sox.ggg.session import GGGError, GGGSession
from sox.ggg.exchange import ExchangeClient
from sox.ggg.trade import TradeClient
from sox.net import http_client
from sox.pricing import price_item, wants_search
from sox.scout import REFRESH_SNAPSHOT_S, STALE_SNAPSHOT_S, LiveFills, ScoutClient, Snapshot
from sox.valuation import candidates
from sox.valuation.allowlists import load_bases, load_mods, load_notables, load_uniques
from sox.valuation.classify import display_name
from sox.valuation.exchange_pricer import exchange_rates
from sox.valuation.index_pricer import index_price_for
from sox.valuation.mods import build_index, unlisted_mods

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
            if why := getattr(exchange, "closed", ""):
                print(watch_ui.exchange_closed(why), file=sys.stderr, flush=True)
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
    try:
        stats = trade.stats()
    except (GGGError, httpx.HTTPError, ValueError) as exc:
        print(watch_ui.error(f"the trade site's list of mods did not load "
                             f"({type(exc).__name__}): only the best known are searched"),
              file=sys.stderr, flush=True)
        return build_index(listed)
    return build_index(listed + unlisted_mods(stats, listed))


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
    closed = getattr(exchange, "closed", "")
    if closed:
        print(watch_ui.exchange_closed(closed), flush=True)
    else:
        _warn_if_stale(fills)       # it promises the books, which are open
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
                    now = getattr(exchange, "closed", "")
                    if now and now != closed:
                        print(watch_ui.exchange_closed(now), flush=True)
                    elif not now:
                        _warn_if_stale(fills)
                    closed = now

                try:
                    priced = price_item(item, index, rates, mod_index, base_rules,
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
                # The total adds up the low prices on screen (owner rule, 2027-01-01).
                stats.record(name, priced.price_ex, priced.searches_used,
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
    priced = price_item(item, index, rates, mod_index, base_rules,
                         unique_rules, notables, trade, cache, cfg, exchange,
                         fills)
    return report.render(item, priced, rates)


if __name__ == "__main__":
    raise SystemExit(main())
