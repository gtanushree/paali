"""Simulate a full shift change in the terminal, without a phone.

    uv run python scripts/simulate_shift.py            # offline: deterministic fakes
    uv run python scripts/simulate_shift.py --live     # real Sarvam, Jev, translation, Claude

Ramesh hands over machine 4 in Hindi (and asks about its history), Selvi hears it in Tamil
and says the speed limit back, nobody acknowledges machine 1's steam leak, so Paali calls the
supervisor: no answer, a retry, and he takes it. The log's hash chain is verified at the end.
Nothing is dialled: escalation calls ring in the simulation only.
"""

import argparse
import asyncio
import logging
import sys
import textwrap
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from paali.domain.model import new_id
from paali.log.store import open_store
from paali.services import live, offline
from paali.settings import get_settings

WIDTH = 96
NAMES = {"Paali": "\033[38;5;29m", "—": "\033[38;5;244m"}
RESET = "\033[0m"


def printer(colour: bool) -> Callable[[str, str], None]:
    def out(who: str, line: str) -> None:
        tint = NAMES.get(who, "\033[38;5;130m") if colour else ""
        end = RESET if colour else ""
        label = f"{who:>8} │ "
        body = textwrap.fill(line, WIDTH, initial_indent=label, subsequent_indent=" " * 8 + " │ ")
        print(f"{tint}{body}{end}")
        if who == "—":
            print()

    return out


async def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--live", action="store_true", help="use the real services from .env")
    parser.add_argument("--db", type=Path, default=None, help="keep the log in this SQLite file")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)

    from paali.demo.shift import run_shift

    services = live(get_settings()) if args.live else offline()
    plant_id = new_id("pl")
    out = printer(sys.stdout.isatty())
    mode = "live services" if args.live else "offline"
    print(f"Paali shift simulation · {mode} · plant {plant_id}\n")
    async with open_store(args.db or ":memory:") as store:
        report = await run_shift(store, plant_id, services, datetime.now(UTC), out)
    ok = (
        len(report.saved_notes) == 1
        and len(report.acknowledged) == 1
        and report.call_outcome == "taken"
        and report.broken_at is None
        and report.breaches == 0
    )
    print(
        "Result:",
        "the shift change completed as expected" if ok else "something did not go as expected",
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
