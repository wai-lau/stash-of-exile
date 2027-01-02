"""Live clipboard pricing feed, for a terminal parked on a second monitor.

Copy an item in game and its price appears here. Nothing to click, no window
to focus, and every entry stays on screen so a session of pricing reads as a
list rather than a series of one-shot answers.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from sox import __version__
from sox.ggg.governor import Budget
from sox.scout import describe_age

DIM = "\033[2m"
BOLD = "\033[1m"
RESET = "\033[0m"
YELLOW = "\033[33m"
CYAN = "\033[36m"
RED = "\033[31m"


@dataclass
class Session:
    priced: int = 0
    junk: int = 0
    unpriced: int = 0
    searches: int = 0
    total_ex: float = 0.0
    best_name: str = ""
    best_ex: float = 0.0
    started: datetime = field(default_factory=datetime.now)

    def record(self, name: str, price_ex: float | None, searches: int,
               junk: bool = False) -> None:
        self.searches += searches
        if price_ex is None:
            # Junk is a verdict, not a failure, so it is counted apart from
            # items the tool genuinely could not price.
            if junk:
                self.junk += 1
            else:
                self.unpriced += 1
            return
        self.priced += 1
        self.total_ex += price_ex
        if price_ex > self.best_ex:
            self.best_ex, self.best_name = price_ex, name


def width() -> int:
    return min(shutil.get_terminal_size((100, 40)).columns, 120)


def rule(char: str = "─") -> str:
    return DIM + char * width() + RESET


def revision() -> str | None:
    """The checked-out commit, read from .git without invoking git.

    A version string is bumped at releases and so cannot say whether a given
    fix is in the process you are looking at. One session repriced the same
    amulet 1,473 times against a bug that was already fixed and pushed, and
    nothing on screen could tell whether that build was the one running.
    """
    root = Path(__file__).resolve().parent.parent.parent
    git = root / ".git"
    try:
        if git.is_file():  # a worktree: .git names the real dir
            git = root / git.read_text().strip().removeprefix("gitdir: ")
        common = git / "commondir"  # branch refs live in the main repo's dir
        common = git / common.read_text().strip() if common.is_file() else git
        ref = (git / "HEAD").read_text().strip()
        if ref.startswith("ref: "):
            name = ref[5:]
            loose = common / name
            if loose.is_file():
                ref = loose.read_text().strip()
            else:  # after a gc the branch sits in packed-refs
                packed = (common / "packed-refs").read_text().splitlines()
                ref = next((line.split()[0] for line in packed
                            if line.endswith(f" {name}")), "")
    except OSError:
        return None
    return ref[:7] or None


def banner(league: str, divine_ex: float, backend: str) -> str:
    build = f"{__version__}" + (f"+{rev}" if (rev := revision()) else "")
    return "\n".join([
        rule("═"),
        f"{BOLD}sox watch{RESET} {DIM}{build}{RESET}"
        f"  ·  {league}  ·  1 div = {divine_ex:,.0f} ex",
        f"{DIM}clipboard: {backend}{RESET}",
        f"{DIM}copy an item in game (Ctrl+C) and it is priced here · Ctrl-D to stop{RESET}",
        rule("═"),
    ])


def interrupted_hint() -> str:
    """Ctrl+C is the game's copy key. Hitting it with the terminal focused is
    a slip, not a request to end the session, so say what actually stops."""
    return f"{DIM}(Ctrl+C is the in-game copy key — press Ctrl-D to stop){RESET}"


def timestamp() -> str:
    return f"{DIM}{datetime.now():%H:%M:%S}{RESET}"


def detected(name: str, note: str) -> str:
    """Printed the instant an item lands on the clipboard.

    A trade search can take seconds once the rate governor starts pacing, and
    a feed that shows nothing until the answer arrives looks broken. The name
    appears immediately; the priced detail follows under it.
    """
    return f"{timestamp()} {BOLD}{name}{RESET}  {DIM}· {note}{RESET}"


def body_lines(body: str) -> str:
    """The priced detail under an already-printed header, flush left."""
    return "\n".join(body.splitlines()[1:])


def entry(body: str) -> str:
    """One priced item under its timestamp.

    The title arrives in its rarity colour, as the game paints it, so bold
    is all the header adds. It used to be tinted by price instead; the
    market row's inverted divine amount is what carries that across a desk.
    """
    lines = body.splitlines()
    head = f"{timestamp()} {BOLD}{lines[0]}{RESET}"
    rest = "\n".join(lines[1:])
    return f"{head}\n{rest}" if rest else head


def status(session: Session, divine_ex: float, budget: Budget | None = None,
           down: float = 0.0) -> str:
    # What GGG has left for us in the tightest window, so the next copy can
    # wait for the window to turn instead of finding a wait line. Nothing
    # until the first search has answered, because the limits are only
    # advertised on responses. In a lockout the budget is moot; what matters
    # is when the search is back.
    left = (f"{budget.remaining}/{budget.limit} left ({_window(budget.period)} window)"
            if budget else "")
    if down:
        left = f"{YELLOW}search down {down / 60:.0f} min{RESET}"
    parts = [
        f"{session.priced} priced",
        f"{session.junk} junk" if session.junk else "",
        f"{session.unpriced} unpriced" if session.unpriced else "",
        f"{session.searches} searches",
        left,
    ]
    total = f"{session.total_ex:,.0f} ex"
    if divine_ex > 0:
        total += f" ({session.total_ex / divine_ex:,.1f} div)"
    separator = f"  {DIM}·{RESET}  "
    line = f"{CYAN}total {total}{RESET}" + separator + separator.join(
        p for p in parts if p
    )
    return f"{rule()}\n{line}\n{rule()}"


def _window(period: int) -> str:
    if period <= 60:
        return f"{period}s"
    if period < 3600:
        return f"{period // 60}min"
    return f"{period // 3600}h"


def waiting(message: str) -> str:
    return f"{DIM}… {message}{RESET}"


def error(message: str) -> str:
    return f"{RED}{BOLD}!! ERROR{RESET}   {RED}{message}{RESET}"


def stale_snapshot(age_s: float) -> str:
    """poe2scout has not taken a snapshot in hours: its fills stand aside
    and the trade-site books price until it does."""
    return (f"{YELLOW}{BOLD}!! exchange snapshot {describe_age(age_s)} old{RESET}  "
            f"{DIM}fills set aside — priced off the trade-site books until "
            f"poe2scout catches up{RESET}")


def exchange_closed(why: str) -> str:
    """Said once: no bulk book can be read, so what the rates come from instead."""
    return (f"{YELLOW}{BOLD}!! exchange closed{RESET}  {DIM}{why} — the divine rate and "
            f"currency come from the game's own trades and the index{RESET}")


def waiting_on_limit(seconds: float, reason: str) -> str:
    return (f"{YELLOW}·· waiting {seconds:.0f}s{RESET}  {DIM}({reason}) — "
            f"copies made while waiting are still picked up{RESET}")
