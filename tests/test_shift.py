"""The whole shift change, end to end, offline: the same run as scripts/simulate_shift.py."""

from datetime import UTC, datetime

from paali.demo.shift import run_shift
from paali.log.store import Store
from paali.services import offline


async def test_a_full_shift_change(store: Store) -> None:
    said: list[tuple[str, str]] = []
    report = await run_shift(
        store,
        "pl_e2e00000001",
        offline(),
        datetime(2026, 12, 1, tzinfo=UTC),
        lambda who, line: said.append((who, line)),
    )
    assert len(report.saved_notes) == 1
    assert len(report.acknowledged) == 1
    assert report.call_outcome == "taken"
    assert report.breaches == 0
    assert report.broken_at is None
    calls = [r for t in report.ticks for r in t.placed]
    assert len(calls) == 2  # no answer, then answered on the retry; the plant head is never called
    assert any(w == "Paali" and "पिछली बार" in line for w, line in said)  # machine memory answered
