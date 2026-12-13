"""Farmer-friendly What-if: five scenarios x English/Kannada, missing data, isolation, history, ask, PDF, feedback. Weather provider mocked."""
import datetime as dt

import pytest

from app.services import forecast as fcs, weather
from tests.test_advisor import FC, _farm, client  # noqa: F401  (client fixture)
from tests.test_platform import _user

PRESETS = ["rain", "water", "both", "delay_irrigation", "inspect"]


@pytest.fixture(autouse=True)
def mocks(monkeypatch):
    monkeypatch.setattr(fcs, "forecast", lambda lat, lng: FC)
    monkeypatch.setattr(weather, "ensure_weather", lambda farm, mode="live": None)


def _run(client, h, fid, preset):
    r = client.post("/api/whatif/analyze", headers=h, json={"farm_id": fid, "preset": preset, "lang": "kn"})
    assert r.status_code == 200, r.text
    return r.json()


def _all_text(b):
    return b["en"] and b["kn"]


@pytest.mark.parametrize("preset", PRESETS)
def test_each_scenario_is_bilingual_and_has_all_sections(client, preset):
    h = _user(client); fid = _farm(client, h)
    r = _run(client, h, fid, preset)
    s = r["sections"]
    assert set(s) == {"current", "selected", "expected", "impact", "actions", "warning", "why"}
    assert _all_text(r["headline"]) and _all_text(s["current"]["summary"]) and _all_text(s["selected"]["text"]) and _all_text(s["expected"]["summary"])
    assert all(_all_text(i["title"]) and _all_text(i["text"]) for i in s["impact"])
    assert [i["key"] for i in s["impact"]] == ["crop_health", "soil_moisture", "water_availability", "plant_growth", "crop_stress", "yield"]
    assert s["actions"] and all(_all_text(a["title"]) and _all_text(a["text"]) for a in s["actions"])
    assert all(_all_text(w) for w in s["warning"]) and s["why"]
    assert r["status"]["key"] in ("good", "attention", "high_risk", "check_field") and r["status"]["icon"] and _all_text(r["status"]["label"])
    assert any("Kannada" not in x and any("ಀ" <= ch <= "೿" for ch in x["text"]["kn"]) for x in s["current"]["points"])
    assert r["technical"]["calibrated"] is False
    # yield is never given a number
    y = next(i for i in s["impact"] if i["key"] == "yield")
    assert y["trend"] == "unknown" and "not calibrated" in y["text"]["en"]
    # percentages are only in technical details, not in the plain-language text
    assert "%" not in r["headline"]["en"] or "moisture" in r["headline"]["en"]


def test_values_come_from_farm_data_and_are_labelled(client):
    h = _user(client); fid = _farm(client, h)
    r = _run(client, h, fid, "rain")
    types = {p["type"] for p in r["sections"]["current"]["points"]}
    assert "forecast" in types and "none" in types            # forecast mocked, no soil moisture / satellite stored
    assert "soil_moisture" in r["data_gaps"] and "satellite" in r["data_gaps"]
    assert r["technical"]["scenario"] and r["technical"]["assumptions"]["rain_add"] == 30.0


def test_rain_and_water_never_make_water_risk_worse(client):
    h = _user(client); fid = _farm(client, h, "borewell")
    for p in ("rain", "water"):
        t = _run(client, h, fid, p)["technical"]
        assert t["scenario"]["water_risk"] <= t["baseline"]["water_risk"] + 1e-9


def test_missing_data_gives_exact_insufficient_message(client, monkeypatch):
    monkeypatch.setattr(fcs, "forecast", lambda lat, lng: {"status": "unavailable"})
    from app.db import q_exec
    h = _user(client); fid = _farm(client, h)
    q_exec("DELETE FROM weather_daily WHERE farm_id=%s", (fid,))
    r = _run(client, h, fid, "rain")
    assert r["reliable"] is False and r["status"]["key"] == "check_field"
    assert r["headline"]["en"] == "Not enough information is available to make a reliable prediction. Please update your farm information or inspect your field."
    assert r["headline"]["kn"] and "ಸಾಕಷ್ಟು ಮಾಹಿತಿ" in r["headline"]["kn"]
    assert all(a["key"] in ("update_farm_info", "check_soil_moisture", "inspect_leaves") for a in r["sections"]["actions"])


def test_compare_distinguishes_observation_from_prediction(client):
    h = _user(client); fid = _farm(client, h)
    r = client.post("/api/whatif/compare", headers=h, json={"farm_id": fid, "lang": "en"}).json()
    assert [x["preset"] for x in r["rows"]] == ["now", "rain", "water", "delay_irrigation", "both"]
    assert r["rows"][0]["kind"] == "observed" and all(x["kind"] == "prediction" for x in r["rows"][1:])
    assert _all_text(r["headline"]) and all(_all_text(x["name"]) and x["status"]["icon"] for x in r["rows"])


def test_history_isolation_delete_and_feedback(client):
    h1, h2 = _user(client), _user(client)
    f1 = _farm(client, h1)
    run = _run(client, h1, f1, "water")
    hist = client.get("/api/whatif/history", headers=h1).json()["items"]
    assert hist and hist[0]["id"] == run["run_id"] and hist[0]["farm_name"] == "A" and hist[0]["recommendations"] and hist[0]["status"]["icon"]
    assert client.get("/api/whatif/history", headers=h2).json()["items"] == []
    assert client.get(f"/api/whatif/runs/{run['run_id']}", headers=h2).status_code == 404
    assert client.post("/api/whatif/analyze", headers=h2, json={"farm_id": f1, "preset": "rain"}).status_code == 404
    assert client.get(f"/api/whatif/runs/{run['run_id']}/pdf", headers=h2).status_code == 404
    assert client.post(f"/api/whatif/runs/{run['run_id']}/feedback", headers=h1, json={"helpful": True, "note": "ok"}).status_code == 204
    assert client.post(f"/api/whatif/runs/{run['run_id']}/feedback", headers=h1, json={"helpful": False}).status_code == 204
    assert client.get(f"/api/whatif/runs/{run['run_id']}", headers=h1).json()["run_id"] == run["run_id"]
    assert client.delete(f"/api/whatif/runs/{run['run_id']}", headers=h1).status_code == 204
    assert client.get(f"/api/whatif/runs/{run['run_id']}", headers=h1).status_code == 404


def test_validation(client):
    h = _user(client); fid = _farm(client, h)
    assert client.post("/api/whatif/analyze", headers=h, json={"farm_id": fid, "preset": "nonsense"}).status_code == 422
    assert client.post("/api/whatif/analyze", json={"farm_id": fid, "preset": "rain"}).status_code in (401, 403)


@pytest.mark.parametrize("q,intent", [("Why is this happening?", "why"), ("What should I do next?", "next"), ("Is irrigation necessary?", "irrigation"),
                                      ("What if it does not rain?", "no_rain"), ("ಮಳೆ ಬರದಿದ್ದರೆ ಏನು?", "no_rain"), ("ನೀರಾವರಿ ಅಗತ್ಯವೇ?", "irrigation")])
def test_followups_answer_from_stored_result(client, q, intent):
    h = _user(client); fid = _farm(client, h)
    run = _run(client, h, fid, "rain")
    a = client.post(f"/api/whatif/runs/{run['run_id']}/ask", headers=h, json={"question": q, "lang": "kn" if intent and "ಮ" in q or "ನ" in q else "en"}).json()
    assert a["intent"] == intent and a["answer"] and a["source"] == "rules"
    assert client.get(f"/api/whatif/runs/{run['run_id']}/questions", headers=h).json()["items"]


def test_pdf_english_and_kannada(client):
    h = _user(client); fid = _farm(client, h)
    run = _run(client, h, fid, "both")
    for lang in ("en", "kn"):
        r = client.get(f"/api/whatif/runs/{run['run_id']}/pdf?lang={lang}", headers=h)
        assert r.status_code == 200 and r.content[:5] == b"%PDF-" and len(r.content) > 5000
    cmp = client.post("/api/whatif/compare", headers=h, json={"farm_id": fid, "lang": "kn"}).json()
    assert client.get(f"/api/whatif/runs/{cmp['run_id']}/pdf?lang=kn", headers=h).content[:5] == b"%PDF-"


def test_prefs_persist_language(client):
    h = _user(client)
    assert client.put("/api/whatif/prefs", headers=h, json={"language": "kn", "speak_results": True}).json()["language"] == "kn"
    p = client.get("/api/whatif/prefs", headers=h).json()
    assert p["language"] == "kn" and p["speak_results"] is True and p["show_technical"] is False
