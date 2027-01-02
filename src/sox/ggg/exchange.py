"""Bulk currency exchange — the book the index never checks.

Currency never reaches the item search, so nothing cross-checks the index
but this: chaos was indexed at 17.6 ex against a book that says 32.5. The
book has liars of its own — the omen's "1,303 offers at one exalted" was a
wall of offline ghosts over a ~6 ex online market — which is why it is read
from sellers who are present, and why the game's own fills outrank it in
exchange_pricer. Same trade2 host as the item search, so it goes through
GGGSession and pays the same rate discipline.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

import httpx

from sox.cache import TTL, Cache
from sox.ggg.session import GGGError, GGGSession, SearchDown, SignInNeeded

BASE = "https://www.pathofexile.com/api/trade2"

# Sellers who are present, measured against the alternatives. "any" is where
# bait lives: the omen showed 8,417 listings at "any" — a wall of offline
# 1-ex ghosts — against 161 online floored at 2 ex, and Masterwork Rune's
# "any" book was 748 one-unit "1 Exalted for 1" traps. "securable" (instant
# buyout) empties the core books outright: the divine ask book held zero
# offers there. At "onlineleague" every book measured was sane — an offer
# from a seller who is present is one you can actually take. Instant-buyout
# truth comes from the game's own fills (exchange_pricer); this book is the
# fallback behind it.
STATUS = "onlineleague"

# How long a book that failed is left alone. A login does not appear by itself,
# and a site that hangs costs half a minute an item.
ASK_AGAIN_S = {True: 3600.0, False: 300.0}      # by "it wants a login"


class ExchangeClosed(GGGError):
    """No book can be read, and not because of a rate limit. Every caller has
    another source: the game's own trades, or the index."""


@dataclass(frozen=True)
class Offer:
    ratio: float   # exalted paid per ONE unit received
    stock: int     # units the seller actually holds, which is the depth


@dataclass(frozen=True)
class Book:
    offers: list[Offer]   # the cheapest page, which is the end that prices
    total: int            # how many offers exist, which is the real breadth


class ExchangeClient:
    def __init__(self, session: GGGSession, cache: Cache, league: str,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._session = session
        self._cache = cache
        self._league = league
        self._clock = clock
        self._ask_again = 0.0
        self.closed = ""        # why no book can be read, in words for the screen

    def _ask(self, query: dict) -> dict:
        if self.closed and self._clock() < self._ask_again:
            raise ExchangeClosed(self.closed)
        try:
            payload = self._session.post(f"{BASE}/exchange/{self._league}", json=query).json()
        except SearchDown:
            raise
        except (GGGError, httpx.HTTPError, ValueError) as exc:
            login = isinstance(exc, SignInNeeded)
            self.closed = ("the trade site now wants a login for it" if login
                           else f"it did not answer ({type(exc).__name__})")
            self._ask_again = self._clock() + ASK_AGAIN_S[login]
            raise ExchangeClosed(self.closed) from exc
        self.closed = ""
        return payload

    def ids(self) -> dict[str, str]:
        """Display name -> exchange id, across every group.

        ~780 ids over 14 groups, which covers every category the index files
        under "currency" and adds waystones, which it does not price at all.
        """
        cached = self._cache.get("exchange_static", "ids")
        if cached is not None:
            return cached

        try:
            payload = self._session.get(f"{BASE}/data/static").json()
        except (GGGError, httpx.HTTPError, ValueError):
            # Names and ids hardly change: an old list beats no answer.
            return self._cache.peek("exchange_static", "ids") or {}
        ids: dict[str, str] = {}
        for group in payload.get("result") or []:
            for entry in group.get("entries") or []:
                text, entry_id = entry.get("text"), entry.get("id")
                if text and entry_id:
                    ids.setdefault(text, entry_id)
        self._cache.put("exchange_static", "ids", ids, ttl=TTL["exchange_static"])
        return ids

    def book(self, item_id: str, have: str = "exalted") -> Book:
        """Offers to sell `item_id`, cheapest first, priced in `have`.

        One side only. This is the ASK side — what the thing costs to buy —
        and it is read cheapest-first, so pagination keeps the end that
        matters and drops the 11,000-exalted tail nobody trades at.
        """
        # The status is part of the key: a book read at "any" answers a
        # different question, and a cached "any" book serving a securable
        # read would hand the bait right back.
        key = f"{self._league}/{STATUS}/{have}/{item_id}"
        cached = self._cache.get("exchange_book", key)
        if cached is not None:
            return Book([Offer(**o) for o in cached["offers"]], cached["total"])

        query = {
            "query": {"status": {"option": STATUS}, "have": [have], "want": [item_id]},
            "sort": {"have": "asc"},
            "engine": "new",
        }
        payload = self._ask(query)

        offers: list[Offer] = []
        for entry in (payload.get("result") or {}).values():
            for offer in ((entry or {}).get("listing") or {}).get("offers") or []:
                paid = (offer.get("exchange") or {}).get("amount")
                got = (offer.get("item") or {}).get("amount")
                if not paid or not got:
                    continue
                # A bundle is how a sub-exalted price is expressed at all:
                # one exalted for 40 wisdom scrolls is 0.025 each.
                offers.append(Offer(
                    ratio=float(paid) / float(got),
                    stock=int((offer.get("item") or {}).get("stock") or 1),
                ))
        offers.sort(key=lambda o: o.ratio)
        # `total` counts the whole book; `offers` is only the page the API
        # returned. Cheapest-first means the page kept is the end that sets
        # the price, but the count must not pretend the book is 100 deep.
        book = Book(offers, int(payload.get("total") or len(offers)))
        self._cache.put(
            "exchange_book", key,
            {"offers": [o.__dict__ for o in offers], "total": book.total},
            ttl=TTL["exchange_book"],
        )
        return book
