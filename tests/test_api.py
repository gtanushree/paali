"""The API against a real (temporary) store: sandbox access, the demo clock, supervisor actions."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from paali.settings import get_settings


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("PAALI_DB_PATH", str(tmp_path / "paali.db"))
    monkeypatch.setenv("PAALI_AUDIO_DIR", str(tmp_path / "audio"))
    monkeypatch.setenv("SCHEDULER_INTERVAL_S", "3600")
    get_settings.cache_clear()
    from paali.api.app import app

    with TestClient(app) as c:
        yield c
    get_settings.cache_clear()


def test_a_sandbox_is_private_to_its_token(client: TestClient) -> None:
    made = client.post("/api/sandbox").json()
    plant = made["plant_id"]
    assert client.get(f"/api/plants/{plant}/floor").status_code == 401
    wrong = {"X-Paali-Token": "0" * 64}
    assert client.get(f"/api/plants/{plant}/floor", headers=wrong).status_code == 403
    floor = client.get(
        f"/api/plants/{plant}/floor", headers={"X-Paali-Token": made["token"]}
    ).json()
    assert floor["plant"]["name"] == "Noyyal Processing Mills"
    assert floor["clock"]["local"].startswith("05:40")
    assert [m["number"] for m in floor["machines"]] == [1, 2, 3, 4, 5]


def test_the_demo_clock_rings_the_supervisor_at_the_deadline(client: TestClient) -> None:
    made = client.post("/api/sandbox").json()
    plant, headers = made["plant_id"], {"X-Paali-Token": made["token"]}
    client.post(f"/api/plants/{plant}/clock", json={"to": "next_shift"}, headers=headers)
    client.post(f"/api/plants/{plant}/clock", json={"to": "deadline"}, headers=headers)
    now = client.get(f"/api/plants/{plant}/now", headers=headers).json()
    assert now["window_closed"]
    assert len(now["ringing"]) == 1
    assert now["ringing"][0]["person"] == "Karthik R."
    call_id = now["ringing"][0]["call_id"]
    assert client.post(f"/api/plants/{plant}/calls/{call_id}/ignore", headers=headers).json()["ok"]
    assert client.get(f"/api/plants/{plant}/now", headers=headers).json()["ringing"] == []


def test_lowering_a_class_needs_a_supervisor_and_a_reason(client: TestClient) -> None:
    made = client.post("/api/sandbox").json()
    plant, headers, people = made["plant_id"], {"X-Paali-Token": made["token"]}, made["people"]
    floor = client.get(f"/api/plants/{plant}/floor", headers=headers).json()
    issue = floor["machines"][0]["issues"][0]["issue_id"]
    url = f"/api/plants/{plant}/issues/{issue}/reclassify"
    as_operator = {"by": people["ramesh"], "to": "info", "reason": "fixed"}
    assert client.post(url, json=as_operator, headers=headers).status_code == 403
    no_reason = {"by": people["karthik"], "to": "info"}
    assert client.post(url, json=no_reason, headers=headers).status_code == 400
    ok = {"by": people["karthik"], "to": "info", "reason": "checked: gasket replaced"}
    assert client.post(url, json=ok, headers=headers).json()["class"] == "info"
    verify = client.get(f"/api/plants/{plant}/verify", headers=headers).json()
    assert verify["intact"]


def test_without_livekit_keys_voice_says_it_is_off(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LIVEKIT_URL", "")
    get_settings.cache_clear()
    assert client.get("/api/health").json()["voice"] is False
    made = client.post("/api/sandbox").json()
    headers = {"X-Paali-Token": made["token"]}
    floor = client.get(f"/api/plants/{made['plant_id']}/floor", headers=headers).json()
    machine = next(m["machine_id"] for m in floor["machines"] if m["number"] == 4)
    body = {"flow": "handover", "machine_id": machine, "person_id": made["people"]["ramesh"]}
    started = client.post(f"/api/plants/{made['plant_id']}/sessions", json=body, headers=headers)
    assert started.status_code == 503
    assert "LiveKit keys are not set" in started.json()["detail"]
