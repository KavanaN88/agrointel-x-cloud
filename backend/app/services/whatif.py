"""Farmer-friendly What-if explanations.

This module does not invent agricultural numbers. It reads the farm's own stored data (crop, planting date, irrigation method, soil values,
observed weather, forecast, soil moisture, latest satellite result) and runs the project's EXISTING engines:
  domain.early_risk           the early-stage water / heat / establishment model (not calibrated on yield data)
  irrigation.compute          FAO-56 style weekly water need
  farm_brain.irrigation_view  the one irrigation answer used everywhere
and then turns the result into plain English and Kannada: what is happening now, what the chosen scenario changes, what it means for the
crop, what to do, what to watch out for, and which data supports it. Numbers are kept in `technical`; they are never the main explanation.

Every statement carries an evidence type (measured, satellite, synthetic, observed, forecast, entered, estimated, none) so model predictions
are never presented as observations. When the data is not enough the result says so (`reliable` is False) instead of guessing.
Kannada wording is written in simple spoken style and still needs review by a native speaker."""
from __future__ import annotations

import datetime as dt
from typing import Any, Optional

from ..db import q_all, q_one
from ..domain import CROPS, clamp, early_risk, mode_for, stage_of
from . import farm_brain, forecast as fcs, irrigation, weather

PRESETS = ("rain", "water", "both", "delay_irrigation", "inspect")
RAIN_ADD_MM = 30.0
INSUFFICIENT = {"en": "Not enough information is available to make a reliable prediction. Please update your farm information or inspect your field.",
                "kn": "ವಿಶ್ವಾಸಾರ್ಹ ಮುನ್ಸೂಚನೆ ನೀಡಲು ಸಾಕಷ್ಟು ಮಾಹಿತಿ ಲಭ್ಯವಿಲ್ಲ. ದಯವಿಟ್ಟು ನಿಮ್ಮ ಜಮೀನಿನ ಮಾಹಿತಿಯನ್ನು ನವೀಕರಿಸಿ ಅಥವಾ ಹೊಲವನ್ನು ಪರಿಶೀಲಿಸಿ."}


def B(en: str, kn: str) -> dict:
    return {"en": en, "kn": kn}


CROP_EN = {"rice": "paddy", "ragi": "ragi", "maize": "maize", "sugarcane": "sugarcane", "cotton": "cotton", "tur": "tur (pigeon pea)", "groundnut": "groundnut"}
CROP_KN = {"rice": "ಭತ್ತ", "ragi": "ರಾಗಿ", "maize": "ಮೆಕ್ಕೆಜೋಳ", "sugarcane": "ಕಬ್ಬು", "cotton": "ಹತ್ತಿ", "tur": "ತೊಗರಿ", "groundnut": "ಕಡಲೆಕಾಯಿ"}
STAGE = {"prePlant": B("before planting", "ಬಿತ್ತನೆಗೂ ಮೊದಲು"), "establishment": B("early growth (establishment)", "ಆರಂಭಿಕ ಬೆಳವಣಿಗೆ (ಸ್ಥಾಪನೆ) ಹಂತ"),
         "vegetative": B("leaf and stem growth", "ಎಲೆ ಮತ್ತು ಕಾಂಡ ಬೆಳೆಯುವ ಹಂತ"), "reproductive": B("flowering and grain setting", "ಹೂ ಬಿಡುವ ಮತ್ತು ಕಾಳು ಕಟ್ಟುವ ಹಂತ"),
         "ripening": B("ripening", "ಕಾಳು ಹಣ್ಣಾಗುವ ಹಂತ")}
STATUS = {"good": {"label": B("Good condition", "ಉತ್ತಮ ಸ್ಥಿತಿ"), "icon": "✔"},
          "attention": {"label": B("Needs attention", "ಗಮನ ಬೇಕು"), "icon": "!"},
          "high_risk": {"label": B("High risk", "ಹೆಚ್ಚಿನ ಅಪಾಯ"), "icon": "▲"},
          "check_field": {"label": B("Check your field", "ನಿಮ್ಮ ಹೊಲವನ್ನು ಪರಿಶೀಲಿಸಿ"), "icon": "?"}}
EVIDENCE = {"measured": B("Measured by a sensor", "ಸೆನ್ಸರ್ ಅಳತೆ"), "satellite": B("From satellite", "ಉಪಗ್ರಹದಿಂದ"), "synthetic": B("SYNTHETIC DEMO data", "ಡೆಮೊ ಕೃತಕ ಮಾಹಿತಿ (SYNTHETIC DEMO)"),
            "observed": B("Weather record", "ಹವಾಮಾನ ದಾಖಲೆ"), "forecast": B("Weather forecast", "ಹವಾಮಾನ ಮುನ್ಸೂಚನೆ"), "entered": B("Entered by you", "ನೀವು ನಮೂದಿಸಿದ್ದು"),
            "estimated": B("Model estimate (prediction)", "ಮಾದರಿ ಅಂದಾಜು (ಮುನ್ಸೂಚನೆ)"), "none": B("Not available", "ಲಭ್ಯವಿಲ್ಲ")}
PRESET_NAME = {"rain": B("+30 mm rain", "+30 ಮಿ.ಮೀ ಮಳೆ"), "water": B("Full irrigation", "ಪೂರ್ಣ ನೀರಾವರಿ"), "both": B("Rain + full irrigation", "ಮಳೆ + ಪೂರ್ಣ ನೀರಾವರಿ"),
               "delay_irrigation": B("Delay irrigation", "ನೀರಾವರಿ ಮುಂದೂಡಿ"), "inspect": B("Inspect the field", "ಹೊಲ ಪರಿಶೀಲಿಸಿ")}
ADJ = {"rain": {"rain_add": RAIN_ADD_MM, "water_full": False}, "water": {"rain_add": 0.0, "water_full": True}, "both": {"rain_add": RAIN_ADD_MM, "water_full": True}}


def mm(v: float) -> str:
    return f"{v:.0f}"


def moisture_band(sm: Optional[float]) -> Optional[str]:
    """Uses the same scale as the early-risk model: 8% is very dry, about 32% is full."""
    if sm is None:
        return None
    n = clamp((sm / 100 - .08) / .24, 0, 1)
    return "low" if n < .33 else "medium" if n < .66 else "good" if n < 1 else "wet"


BAND = {"low": B("low (dry)", "ಕಡಿಮೆ (ಒಣಗಿದೆ)"), "medium": B("medium", "ಮಧ್ಯಮ"), "good": B("good", "ಉತ್ತಮ"), "wet": B("very wet", "ತುಂಬಾ ಒದ್ದೆ")}
SRC = {"sensor": "measured", "entered": "entered"}


# ------------------------------------------------------------------------------------------------------------------------ data
def gather(farm: dict, now: Optional[dt.datetime] = None) -> dict:
    now = now or dt.datetime.now(dt.timezone.utc)
    fid = str(farm["id"])
    last = q_one("SELECT max(fetched_at) AS f FROM weather_daily WHERE farm_id=%s", (fid,))
    if not last or not last["f"] or (now - last["f"]).total_seconds() > 12 * 3600:      # refresh at most twice a day; failures are harmless
        try:
            weather.ensure_weather(farm, "live")
        except Exception:
            pass
    wx = weather.summary(fid, farm["crop_type"])
    mix = q_one("SELECT count(*) FILTER (WHERE source='synthetic') AS syn, count(*) AS n FROM weather_daily WHERE farm_id=%s AND obs_date >= current_date - 14", (fid,))
    wx_kind = "none" if not wx["has_data"] else "synthetic" if (mix["syn"] or 0) > 0 else "observed"
    c = q_one("SELECT ST_Y(ST_Centroid(boundary)) AS lat, ST_X(ST_Centroid(boundary)) AS lng FROM farms WHERE id=%s", (fid,))
    fc = fcs.forecast(c["lat"], c["lng"])
    sensor = q_one("SELECT soil_moisture_pct, recorded_at FROM sensor_readings WHERE farm_id=%s AND soil_moisture_pct IS NOT NULL ORDER BY recorded_at DESC LIMIT 1", (fid,))
    if sensor and (now - sensor["recorded_at"]).total_seconds() < 86400:
        moisture = (sensor["soil_moisture_pct"], "sensor")
    elif farm.get("soil_moisture_pct") is not None:
        moisture = (farm["soil_moisture_pct"], "entered")
    else:
        moisture = (None, None)
    latest = q_one("""SELECT r.anomaly_state, r.severity, o.acquired_at, o.source, o.ndvi_mean, o.expected_ndvi, o.pct_stress
                      FROM crop_health_results r JOIN satellite_observations o ON o.id=r.observation_id
                      WHERE r.farm_id=%s AND o.usable AND o.acquired_at::date >= %s ORDER BY o.acquired_at DESC LIMIT 1""", (fid, farm["planting_date"]))
    yields = q_one("SELECT count(*) AS n FROM yield_records WHERE farm_id=%s", (fid,))["n"]
    soil_fields = ("soil_ph", "organic_carbon_pct", "nitrogen_kg_ha", "phosphorus_kg_ha", "potassium_kg_ha", "sand_pct", "silt_pct", "clay_pct")
    fc_ok = fc.get("status") == "ok" and bool(fc.get("daily"))
    daily = fc["daily"] if fc_ok else []
    day = (now.date() - farm["planting_date"]).days
    return {"farm": farm, "now": now, "day": day, "stage": stage_of(farm["crop_type"], day), "wx": wx, "wx_kind": wx_kind, "fc": fc, "fc_ok": fc_ok, "daily": daily,
            "rain7": sum((d.get("rain_mm") or 0) for d in daily), "rain3": sum((d.get("rain_mm") or 0) for d in daily[:3]),
            "moisture": moisture, "latest": latest, "yield_records": yields, "soil_known": sum(1 for k in soil_fields if farm.get(k) is not None)}


def _gaps(ctx: dict) -> list[str]:
    g = []
    if ctx["moisture"][0] is None:
        g.append("soil_moisture")
    if ctx["wx_kind"] == "none":
        g.append("observed_weather")
    if not ctx["fc_ok"]:
        g.append("forecast")
    if not ctx["latest"]:
        g.append("satellite")
    if ctx["soil_known"] == 0:
        g.append("soil_values")
    return g


GAP_LABEL = {"soil_moisture": B("Soil moisture reading", "ಮಣ್ಣಿನ ತೇವಾಂಶದ ಅಳತೆ"), "observed_weather": B("Recent rain and temperature record", "ಇತ್ತೀಚಿನ ಮಳೆ ಮತ್ತು ತಾಪಮಾನ ದಾಖಲೆ"),
             "forecast": B("Weather forecast", "ಹವಾಮಾನ ಮುನ್ಸೂಚನೆ"), "satellite": B("Satellite crop reading", "ಉಪಗ್ರಹ ಬೆಳೆ ಅಳತೆ"),
             "soil_values": B("Soil test values", "ಮಣ್ಣಿನ ಪರೀಕ್ಷಾ ಮೌಲ್ಯಗಳು")}


def _reliable(ctx: dict, base: dict) -> bool:
    """A prediction needs at least one real weather source (recent record or forecast) and a model confidence that is not tiny."""
    return (ctx["wx_kind"] != "none" or ctx["fc_ok"]) and base["model_confidence"] >= .3


def _status(level: str, reliable: bool, latest: Optional[dict], conf: float = 1.0) -> str:
    if not reliable:
        return "check_field"
    k = {"low": "good", "moderate": "attention", "high": "high_risk"}[level]
    if k == "good" and conf < .5:
        return "attention"                      # never say "good" when much of the input is missing
    if k == "good" and latest and latest.get("anomaly_state") in ("NEW", "ONGOING", "WORSENING") and (latest.get("severity") or 0) >= 2:
        return "attention"                      # the satellite saw weaker areas; the model alone would have said "good"
    return k


def _word(base: dict, sc: dict, key: str) -> str:
    d = sc[key] - base[key]
    return "lower" if d <= -.05 else "higher" if d >= .05 else "same"


# ------------------------------------------------------------------------------------------------------------------------ text pieces
def _names(ctx: dict) -> tuple[dict, dict]:
    k = ctx["farm"]["crop_type"]
    return B(CROP_EN.get(k, k), CROP_KN.get(k, k)), STAGE[ctx["stage"]]


def _sat_phrase(ctx: dict) -> Optional[tuple[dict, str]]:
    s = ctx["latest"]
    if not s or s.get("ndvi_mean") is None or not s.get("expected_ndvi"):
        return None
    ratio = s["ndvi_mean"] / s["expected_ndvi"] if s["expected_ndvi"] else 1
    when = s["acquired_at"].strftime("%d %b %Y")
    syn = s.get("source") == "synthetic"
    tag_en, tag_kn = (" (SYNTHETIC DEMO)", " (ಡೆಮೊ ಕೃತಕ ಮಾಹಿತಿ)") if syn else ("", "")
    if ratio >= .9:
        en, kn = "close to the growth expected at this age", "ಈ ವಯಸ್ಸಿಗೆ ನಿರೀಕ್ಷಿತ ಬೆಳವಣಿಗೆಗೆ ಹತ್ತಿರ ಇದೆ"
    elif ratio >= .75:
        en, kn = "a little below the growth expected at this age", "ಈ ವಯಸ್ಸಿಗೆ ನಿರೀಕ್ಷಿತ ಬೆಳವಣಿಗೆಗಿಂತ ಸ್ವಲ್ಪ ಕಡಿಮೆ ಇದೆ"
    else:
        en, kn = "clearly below the growth expected at this age", "ಈ ವಯಸ್ಸಿಗೆ ನಿರೀಕ್ಷಿತ ಬೆಳವಣಿಗೆಗಿಂತ ಸ್ಪಷ್ಟವಾಗಿ ಕಡಿಮೆ ಇದೆ"
    return B(f"The latest satellite reading ({when}){tag_en} shows the crop {en}.", f"ಇತ್ತೀಚಿನ ಉಪಗ್ರಹ ಅಳತೆ ({when}){tag_kn} ಪ್ರಕಾರ ಬೆಳೆ {kn}."), ("synthetic" if syn else "satellite")


def _current(ctx: dict, base: dict, reliable: bool) -> dict:
    crop, stage = _names(ctx)
    farm = ctx["farm"]
    pts: list[dict] = []
    pts.append({"text": B(f"Your {crop['en']} on '{farm['name']}' is {ctx['day']} days old, in the {stage['en']} stage.",
                          f"'{farm['name']}' ನಲ್ಲಿರುವ ನಿಮ್ಮ {crop['kn']} ಬೆಳೆಗೆ {ctx['day']} ದಿನ ಆಗಿದೆ; ಈಗ {stage['kn']}ದಲ್ಲಿದೆ."), "type": "entered"})
    sm, src = ctx["moisture"]
    if sm is not None:
        band = BAND[moisture_band(sm)]
        pts.append({"text": B(f"Soil moisture is {sm:.0f}% ({EVIDENCE[SRC[src]]['en'].lower()}), which is {band['en']}.",
                              f"ಮಣ್ಣಿನ ತೇವಾಂಶ {sm:.0f}% ({EVIDENCE[SRC[src]]['kn']}); ಇದು {band['kn']} ಮಟ್ಟ."), "type": SRC[src]})
    else:
        pts.append({"text": B("Soil moisture has not been measured, so we cannot say how dry or wet the soil is.",
                              "ಮಣ್ಣಿನ ತೇವಾಂಶವನ್ನು ಅಳೆದಿಲ್ಲ, ಆದ್ದರಿಂದ ಮಣ್ಣು ಎಷ್ಟು ಒಣ ಅಥವಾ ಒದ್ದೆ ಇದೆ ಎಂದು ಹೇಳಲಾಗುವುದಿಲ್ಲ."), "type": "none"})
    if ctx["wx_kind"] != "none":
        syn = ctx["wx_kind"] == "synthetic"
        pts.append({"text": B(f"In the last 14 days about {mm(ctx['wx']['rain14'])} mm of rain was recorded" + (" (SYNTHETIC DEMO weather)." if syn else "."),
                              f"ಕಳೆದ 14 ದಿನಗಳಲ್ಲಿ ಸುಮಾರು {mm(ctx['wx']['rain14'])} ಮಿ.ಮೀ ಮಳೆ ದಾಖಲಾಗಿದೆ" + (" (ಡೆಮೊ ಕೃತಕ ಹವಾಮಾನ)." if syn else ".")),
                    "type": "synthetic" if syn else "observed"})
    else:
        pts.append({"text": B("No recent rain record is stored for this farm.", "ಈ ಜಮೀನಿಗೆ ಇತ್ತೀಚಿನ ಮಳೆ ದಾಖಲೆ ಸಂಗ್ರಹವಾಗಿಲ್ಲ."), "type": "none"})
    if ctx["fc_ok"]:
        pts.append({"text": B(f"The 7-day weather forecast shows about {mm(ctx['rain7'])} mm of rain in total.", f"7 ದಿನಗಳ ಹವಾಮಾನ ಮುನ್ಸೂಚನೆ ಪ್ರಕಾರ ಒಟ್ಟು ಸುಮಾರು {mm(ctx['rain7'])} ಮಿ.ಮೀ ಮಳೆ ಬರಬಹುದು."), "type": "forecast"})
    else:
        pts.append({"text": B("The weather forecast could not be loaded right now.", "ಹವಾಮಾನ ಮುನ್ಸೂಚನೆಯನ್ನು ಈಗ ಪಡೆಯಲು ಆಗಲಿಲ್ಲ."), "type": "none"})
    sp = _sat_phrase(ctx)
    if sp:
        pts.append({"text": sp[0], "type": sp[1]})
    else:
        pts.append({"text": B("No usable satellite reading is available yet.", "ಬಳಸಬಹುದಾದ ಉಪಗ್ರಹ ಅಳತೆ ಇನ್ನೂ ಲಭ್ಯವಿಲ್ಲ."), "type": "none"})
    if reliable:
        lv = base["levels"]["water"]
        s = {"low": B("Right now the crop seems to be getting enough water.", "ಈಗ ಬೆಳೆಗೆ ಸಾಕಷ್ಟು ನೀರು ಸಿಗುತ್ತಿರುವಂತೆ ಕಾಣುತ್ತದೆ."),
             "moderate": B("Right now the water supply looks only partly enough for the crop.", "ಈಗ ಬೆಳೆಗೆ ನೀರಿನ ಪೂರೈಕೆ ಭಾಗಶಃ ಮಾತ್ರ ಸಾಕಾಗುವಂತೆ ಕಾಣುತ್ತದೆ."),
             "high": B("Right now the crop may not be getting enough water.", "ಈಗ ಬೆಳೆಗೆ ಸಾಕಷ್ಟು ನೀರು ಸಿಗದೇ ಇರಬಹುದು.")}[lv]
    else:
        s = B("There is not enough information to judge the crop's water situation reliably.", "ಬೆಳೆಯ ನೀರಿನ ಸ್ಥಿತಿಯನ್ನು ವಿಶ್ವಾಸಾರ್ಹವಾಗಿ ಹೇಳಲು ಸಾಕಷ್ಟು ಮಾಹಿತಿ ಇಲ್ಲ.")
    return {"summary": s, "points": pts}


def _selected(preset: str, ctx: dict) -> dict:
    rainfed = ctx["farm"]["irrigation_type"] == "rainfed"
    t = {"rain": B("You chose: What if about 30 mm of extra rain arrives (roughly a good rain)? This is a 'what if', not a forecast. The real forecast is shown separately.",
                   "ನೀವು ಆಯ್ಕೆ ಮಾಡಿದ್ದು: ಸುಮಾರು 30 ಮಿ.ಮೀ ಹೆಚ್ಚುವರಿ ಮಳೆ (ಒಳ್ಳೆಯ ಮಳೆ) ಬಂದರೆ ಏನಾಗುತ್ತದೆ? ಇದು 'ಒಂದು ವೇಳೆ' ಲೆಕ್ಕ, ಮುನ್ಸೂಚನೆ ಅಲ್ಲ. ನಿಜವಾದ ಮುನ್ಸೂಚನೆಯನ್ನು ಬೇರೆಯಾಗಿ ತೋರಿಸಲಾಗಿದೆ."),
         "water": B("You chose: What if you give the crop full irrigation (water it fully)?", "ನೀವು ಆಯ್ಕೆ ಮಾಡಿದ್ದು: ಬೆಳೆಗೆ ಪೂರ್ಣ ನೀರಾವರಿ ಕೊಟ್ಟರೆ ಏನಾಗುತ್ತದೆ?"),
         "both": B("You chose: What if about 30 mm of rain arrives and you also give full irrigation?", "ನೀವು ಆಯ್ಕೆ ಮಾಡಿದ್ದು: ಸುಮಾರು 30 ಮಿ.ಮೀ ಮಳೆ ಬಂದು ನೀವೂ ಪೂರ್ಣ ನೀರಾವರಿ ಕೊಟ್ಟರೆ ಏನಾಗುತ್ತದೆ?"),
         "delay_irrigation": B("You chose: What if you delay irrigation for now?", "ನೀವು ಆಯ್ಕೆ ಮಾಡಿದ್ದು: ನೀರಾವರಿಯನ್ನು ಸದ್ಯಕ್ಕೆ ಮುಂದೂಡಿದರೆ ಏನಾಗುತ್ತದೆ?"),
         "inspect": B("You chose: Inspect the field yourself before deciding anything.", "ನೀವು ಆಯ್ಕೆ ಮಾಡಿದ್ದು: ಏನನ್ನೂ ನಿರ್ಧರಿಸುವ ಮೊದಲು ಹೊಲವನ್ನು ನೀವೇ ಪರಿಶೀಲಿಸುವುದು.")}[preset]
    note = None
    if preset in ("water", "both") and rainfed:
        note = B("Your farm is recorded as rainfed (no irrigation source). Full irrigation is only possible if you can bring water, for example from a tank or borewell.",
                 "ನಿಮ್ಮ ಜಮೀನನ್ನು ಮಳೆಯಾಧಾರಿತ (ನೀರಾವರಿ ಮೂಲ ಇಲ್ಲ) ಎಂದು ದಾಖಲಿಸಲಾಗಿದೆ. ಟ್ಯಾಂಕ್ ಅಥವಾ ಬೋರ್‌ವೆಲ್‌ನಿಂದ ನೀರು ತರಲು ಸಾಧ್ಯವಾದರೆ ಮಾತ್ರ ಪೂರ್ಣ ನೀರಾವರಿ ಸಾಧ್ಯ.")
    if preset == "delay_irrigation" and rainfed:
        note = B("Your farm is recorded as rainfed, so it does not depend on irrigation anyway.", "ನಿಮ್ಮ ಜಮೀನು ಮಳೆಯಾಧಾರಿತ ಎಂದು ದಾಖಲಾಗಿದೆ, ಆದ್ದರಿಂದ ಅದು ನೀರಾವರಿಯ ಮೇಲೆ ಅವಲಂಬಿತವಾಗಿಲ್ಲ.")
    return {"text": t, "note": note}


def _mfarm(farm: dict, ctx: dict) -> dict:
    """The model reads soil_moisture_pct from the farm row; give it the freshest value we hold (sensor if recent, else the entered one)."""
    return {**farm, "soil_moisture_pct": ctx["moisture"][0]}


def _model(farm: dict, ctx: dict, preset: str) -> tuple[dict, Optional[dict]]:
    wx = ctx["wx"]
    farm = _mfarm(farm, ctx)
    base = early_risk(farm, wx, {})
    if preset in ADJ:
        return base, early_risk(farm, wx, ADJ[preset])
    if preset == "delay_irrigation":
        return base, early_risk({**farm, "irrigation_type": "rainfed"}, wx, {})        # no irrigation water supplied
    return base, None


def _expected(preset: str, ctx: dict, base: dict, sc: Optional[dict], reliable: bool, iv: dict) -> dict:
    if not reliable:
        return {"summary": B("A prediction is not reliable with the information we have.", "ಈಗಿರುವ ಮಾಹಿತಿಯಿಂದ ಮುನ್ಸೂಚನೆ ವಿಶ್ವಾಸಾರ್ಹವಾಗಿರುವುದಿಲ್ಲ."), "points": [], "direction": "unknown"}
    pts: list[dict] = []
    if preset == "inspect":
        s = B("Walking the field does not change the crop, but it gives the most reliable new information and can confirm or rule out the possible causes.",
              "ಹೊಲದಲ್ಲಿ ಸುತ್ತಾಡಿ ನೋಡುವುದು ಬೆಳೆಯನ್ನು ಬದಲಿಸುವುದಿಲ್ಲ, ಆದರೆ ಅದು ಅತ್ಯಂತ ವಿಶ್ವಾಸಾರ್ಹ ಹೊಸ ಮಾಹಿತಿ ನೀಡುತ್ತದೆ ಮತ್ತು ಸಂಭವನೀಯ ಕಾರಣಗಳನ್ನು ದೃಢಪಡಿಸಲು ಅಥವಾ ತಳ್ಳಿಹಾಕಲು ಸಹಾಯ ಮಾಡುತ್ತದೆ.")
        if ctx["moisture"][0] is None:
            pts.append({"text": B("It would also give you the soil moisture reading we are missing.", "ನಮಗೆ ಬೇಕಾಗಿರುವ ಮಣ್ಣಿನ ತೇವಾಂಶದ ಅಳತೆಯನ್ನೂ ಇದು ನೀಡುತ್ತದೆ."), "type": "estimated"})
        return {"summary": s, "points": pts, "direction": "same"}
    wd, od = _word(base, sc, "water_risk"), _word(base, sc, "overall_risk")
    if preset == "rain":
        s = {"lower": B("If about 30 mm of rain arrives, the soil gets extra water and the crop may face less water stress.", "ಸುಮಾರು 30 ಮಿ.ಮೀ ಮಳೆ ಬಂದರೆ ಮಣ್ಣಿಗೆ ಹೆಚ್ಚುವರಿ ನೀರು ಸಿಗುತ್ತದೆ ಮತ್ತು ಬೆಳೆಗೆ ನೀರಿನ ಒತ್ತಡ ಕಡಿಮೆಯಾಗಬಹುದು."),
             "same": B("If about 30 mm of rain arrives, it would make little difference to the water stress of the crop.", "ಸುಮಾರು 30 ಮಿ.ಮೀ ಮಳೆ ಬಂದರೂ ಬೆಳೆಯ ನೀರಿನ ಒತ್ತಡದಲ್ಲಿ ಹೆಚ್ಚು ವ್ಯತ್ಯಾಸ ಆಗುವುದಿಲ್ಲ."),
             "higher": B("Extra rain is not expected to reduce the water stress of the crop.", "ಹೆಚ್ಚುವರಿ ಮಳೆಯಿಂದ ಬೆಳೆಯ ನೀರಿನ ಒತ್ತಡ ಕಡಿಮೆಯಾಗುವ ನಿರೀಕ್ಷೆ ಇಲ್ಲ.")}[wd]
    elif preset == "water":
        s = {"lower": B("If you give full irrigation, the crop would get the water it needs and the water stress may be lower.", "ಪೂರ್ಣ ನೀರಾವರಿ ಕೊಟ್ಟರೆ ಬೆಳೆಗೆ ಬೇಕಾದ ನೀರು ಸಿಗುತ್ತದೆ ಮತ್ತು ನೀರಿನ ಒತ್ತಡ ಕಡಿಮೆಯಾಗಬಹುದು."),
             "same": B("Full irrigation would add little benefit, because the crop is already getting about the water it needs.", "ಬೆಳೆಗೆ ಈಗಾಗಲೇ ಬೇಕಾದಷ್ಟು ನೀರು ಸಿಗುತ್ತಿರುವುದರಿಂದ ಪೂರ್ಣ ನೀರಾವರಿಯಿಂದ ಹೆಚ್ಚಿನ ಲಾಭ ಇರುವುದಿಲ್ಲ."),
             "higher": B("Full irrigation is not expected to reduce the water stress.", "ಪೂರ್ಣ ನೀರಾವರಿಯಿಂದ ನೀರಿನ ಒತ್ತಡ ಕಡಿಮೆಯಾಗುವ ನಿರೀಕ್ಷೆ ಇಲ್ಲ.")}[wd]
    elif preset == "both":
        rain_only = early_risk(_mfarm(ctx["farm"], ctx), ctx["wx"], ADJ["rain"])
        extra = rain_only["levels"]["water"] == "low"
        s = (B("Rain alone would already give the crop enough water, so adding full irrigation on top would add little and could waste water.",
               "ಮಳೆಯೊಂದೇ ಬೆಳೆಗೆ ಸಾಕಷ್ಟು ನೀರು ಕೊಡುವುದರಿಂದ ಅದರ ಮೇಲೆ ಪೂರ್ಣ ನೀರಾವರಿ ಕೊಟ್ಟರೆ ಹೆಚ್ಚಿನ ಲಾಭ ಇರುವುದಿಲ್ಲ, ನೀರು ವ್ಯರ್ಥವಾಗಬಹುದು.") if extra and wd != "higher" else
             {"lower": B("With both rain and full irrigation the crop would get plenty of water and the water stress may be much lower.", "ಮಳೆ ಮತ್ತು ಪೂರ್ಣ ನೀರಾವರಿ ಎರಡೂ ಸಿಕ್ಕರೆ ಬೆಳೆಗೆ ಧಾರಾಳ ನೀರು ಸಿಗುತ್ತದೆ ಮತ್ತು ನೀರಿನ ಒತ್ತಡ ಬಹಳ ಕಡಿಮೆಯಾಗಬಹುದು."),
              "same": B("Rain and irrigation together would make little difference to the water stress.", "ಮಳೆ ಮತ್ತು ನೀರಾವರಿ ಒಟ್ಟಿಗೆ ಸಿಕ್ಕರೂ ನೀರಿನ ಒತ್ತಡದಲ್ಲಿ ಹೆಚ್ಚು ವ್ಯತ್ಯಾಸ ಆಗುವುದಿಲ್ಲ."),
              "higher": B("Rain and irrigation together are not expected to reduce the water stress.", "ಮಳೆ ಮತ್ತು ನೀರಾವರಿ ಒಟ್ಟಿಗೆ ಸಿಕ್ಕರೂ ನೀರಿನ ಒತ್ತಡ ಕಡಿಮೆಯಾಗುವ ನಿರೀಕ್ಷೆ ಇಲ್ಲ.")}[wd])
    else:   # delay_irrigation
        if ctx["farm"]["irrigation_type"] == "rainfed":
            s = B("Because the farm has no irrigation source, delaying irrigation changes nothing; the crop depends on rain.", "ಈ ಜಮೀನಿಗೆ ನೀರಾವರಿ ಮೂಲ ಇಲ್ಲದ ಕಾರಣ ನೀರಾವರಿ ಮುಂದೂಡಿದರೂ ಬದಲಾವಣೆ ಇಲ್ಲ; ಬೆಳೆ ಮಳೆಯನ್ನೇ ಅವಲಂಬಿಸಿದೆ.")
        else:
            s = {"higher": B("If irrigation is delayed, the soil may keep drying and the crop may face more water stress, especially in hot weather.", "ನೀರಾವರಿ ಮುಂದೂಡಿದರೆ ಮಣ್ಣು ಒಣಗುತ್ತಲೇ ಇರಬಹುದು ಮತ್ತು ವಿಶೇಷವಾಗಿ ಬಿಸಿ ವಾತಾವರಣದಲ್ಲಿ ಬೆಳೆಗೆ ನೀರಿನ ಒತ್ತಡ ಹೆಚ್ಚಾಗಬಹುದು."),
                 "same": B("A short delay in irrigation would probably make little difference right now.", "ನೀರಾವರಿಯನ್ನು ಸ್ವಲ್ಪ ಮುಂದೂಡಿದರೆ ಈಗ ಹೆಚ್ಚು ವ್ಯತ್ಯಾಸ ಆಗುವ ಸಾಧ್ಯತೆ ಕಡಿಮೆ."),
                 "lower": B("A delay would probably not hurt the crop right now.", "ಈಗ ನೀರಾವರಿ ಮುಂದೂಡುವುದರಿಂದ ಬೆಳೆಗೆ ತೊಂದರೆ ಆಗುವ ಸಾಧ್ಯತೆ ಕಡಿಮೆ.")}[wd]
        if iv.get("needed") == "wait":
            pts.append({"text": B(f"Rain of about {mm(iv['rain_next3_mm'])} mm is forecast in the next 3 days, so waiting can save water. Check the soil after the rain.",
                                  f"ಮುಂದಿನ 3 ದಿನಗಳಲ್ಲಿ ಸುಮಾರು {mm(iv['rain_next3_mm'])} ಮಿ.ಮೀ ಮಳೆ ಮುನ್ಸೂಚನೆ ಇದೆ, ಆದ್ದರಿಂದ ಕಾಯುವುದರಿಂದ ನೀರು ಉಳಿಯುತ್ತದೆ. ಮಳೆಯ ನಂತರ ಮಣ್ಣನ್ನು ನೋಡಿ."), "type": "forecast"})
        elif iv.get("needed") in ("soon", "plan", "check_first"):
            pts.append({"text": B("The weekly water estimate says the crop needs more water than rain will supply, so do not delay for long.",
                                  "ವಾರದ ನೀರಿನ ಅಂದಾಜಿನ ಪ್ರಕಾರ ಮಳೆಗಿಂತ ಹೆಚ್ಚು ನೀರು ಬೆಳೆಗೆ ಬೇಕು, ಆದ್ದರಿಂದ ಹೆಚ್ಚು ಕಾಲ ಮುಂದೂಡಬೇಡಿ."), "type": "estimated"})
    if sc is not None and preset != "delay_irrigation":
        pts.append({"text": {"lower": B("Overall, the chance of trouble for the crop looks lower than now.", "ಒಟ್ಟಾರೆ ಬೆಳೆಗೆ ತೊಂದರೆಯ ಸಾಧ್ಯತೆ ಈಗಿಗಿಂತ ಕಡಿಮೆ ಕಾಣುತ್ತದೆ."),
                            "same": B("Overall, the chance of trouble for the crop looks about the same as now.", "ಒಟ್ಟಾರೆ ಬೆಳೆಗೆ ತೊಂದರೆಯ ಸಾಧ್ಯತೆ ಈಗಿನಷ್ಟೇ ಕಾಣುತ್ತದೆ."),
                            "higher": B("Overall, the chance of trouble for the crop looks higher than now.", "ಒಟ್ಟಾರೆ ಬೆಳೆಗೆ ತೊಂದರೆಯ ಸಾಧ್ಯತೆ ಈಗಿಗಿಂತ ಹೆಚ್ಚು ಕಾಣುತ್ತದೆ.")}[od], "type": "estimated"})
    return {"summary": s, "points": pts, "direction": wd}


def _impact(preset: str, ctx: dict, base: dict, sc: Optional[dict], reliable: bool, wd: str) -> list[dict]:
    """Six topics. `trend` is better | same | worse | unknown, always with words next to it (never colour alone)."""
    crop, stage = _names(ctx)
    out: list[dict] = []
    T = lambda key, title, text, trend, typ: out.append({"key": key, "title": title, "text": text, "trend": trend, "type": typ})
    trend = {"lower": "better", "same": "same", "higher": "worse"}[wd] if (reliable and preset != "inspect") else "unknown"
    sp = _sat_phrase(ctx)
    T("crop_health", B("Crop health", "ಬೆಳೆಯ ಆರೋಗ್ಯ"),
      (sp[0] if sp else B("There is no satellite reading yet, so crop health is not measured.", "ಉಪಗ್ರಹ ಅಳತೆ ಇನ್ನೂ ಇಲ್ಲ, ಆದ್ದರಿಂದ ಬೆಳೆಯ ಆರೋಗ್ಯವನ್ನು ಅಳೆದಿಲ್ಲ.")),
      "unknown" if preset == "inspect" or not reliable else trend if sp is None else trend, sp[1] if sp else "none")
    sm, src = ctx["moisture"]
    if preset in ("rain", "water", "both") and reliable:
        txt = B("The soil would probably hold more water than now.", "ಮಣ್ಣಿನಲ್ಲಿ ಈಗಿಗಿಂತ ಹೆಚ್ಚು ನೀರು ಇರುವ ಸಾಧ್ಯತೆ ಇದೆ.")
        tr = "better" if (wd != "higher") else "same"
    elif preset == "delay_irrigation" and reliable and ctx["farm"]["irrigation_type"] != "rainfed":
        txt = B("The soil would probably keep losing moisture until irrigation or rain comes.", "ನೀರಾವರಿ ಅಥವಾ ಮಳೆ ಬರುವವರೆಗೆ ಮಣ್ಣಿನ ತೇವಾಂಶ ಕಡಿಮೆಯಾಗುತ್ತಲೇ ಇರಬಹುದು.")
        tr = "worse" if wd == "higher" else "same"
    else:
        txt = B("Checking the soil with your hand at root depth is the best way to know its moisture.", "ಬೇರಿನ ಆಳದಲ್ಲಿ ಕೈಯಿಂದ ಮಣ್ಣನ್ನು ಮುಟ್ಟಿ ನೋಡುವುದೇ ತೇವಾಂಶ ತಿಳಿಯಲು ಉತ್ತಮ ದಾರಿ.")
        tr = "unknown"
    if sm is not None:
        txt = B(f"Now: {sm:.0f}% ({BAND[moisture_band(sm)]['en']}). " + txt["en"], f"ಈಗ: {sm:.0f}% ({BAND[moisture_band(sm)]['kn']}). " + txt["kn"])
    T("soil_moisture", B("Soil moisture", "ಮಣ್ಣಿನ ತೇವಾಂಶ"), txt, tr, SRC[src] if src else "estimated")
    irr = ctx["farm"]["irrigation_type"]
    T("water_availability", B("Water availability", "ನೀರಿನ ಲಭ್ಯತೆ"),
      B(f"Your water source is recorded as {irr}." + (f" Forecast rain over 7 days is about {mm(ctx['rain7'])} mm." if ctx["fc_ok"] else " The rain forecast is not available."),
        f"ನಿಮ್ಮ ನೀರಿನ ಮೂಲ '{irr}' ಎಂದು ದಾಖಲಾಗಿದೆ." + (f" 7 ದಿನಗಳ ಮಳೆ ಮುನ್ಸೂಚನೆ ಸುಮಾರು {mm(ctx['rain7'])} ಮಿ.ಮೀ." if ctx["fc_ok"] else " ಮಳೆ ಮುನ್ಸೂಚನೆ ಲಭ್ಯವಿಲ್ಲ.")),
      trend, "forecast" if ctx["fc_ok"] else "entered")
    grow = {"establishment": B("In early growth, young plants have short roots and are easily hurt by dry soil.", "ಆರಂಭಿಕ ಹಂತದಲ್ಲಿ ಸಸಿಗಳ ಬೇರು ಚಿಕ್ಕದಿರುವುದರಿಂದ ಮಣ್ಣು ಒಣಗಿದರೆ ಬೇಗ ತೊಂದರೆಯಾಗುತ್ತದೆ."),
            "vegetative": B("While leaves and stems are growing, steady water helps the plant grow well.", "ಎಲೆ ಮತ್ತು ಕಾಂಡ ಬೆಳೆಯುವಾಗ ಸ್ಥಿರವಾದ ನೀರು ಗಿಡ ಚೆನ್ನಾಗಿ ಬೆಳೆಯಲು ಸಹಾಯ ಮಾಡುತ್ತದೆ."),
            "reproductive": B("Flowering and grain setting is the most sensitive time; water shortage now can reduce grain.", "ಹೂ ಬಿಡುವ ಮತ್ತು ಕಾಳು ಕಟ್ಟುವ ಸಮಯ ಅತ್ಯಂತ ಸೂಕ್ಷ್ಮ; ಈಗ ನೀರಿನ ಕೊರತೆಯಾದರೆ ಕಾಳು ಕಡಿಮೆಯಾಗಬಹುದು."),
            "ripening": B("Near ripening the crop needs little extra water; too much can delay ripening.", "ಹಣ್ಣಾಗುವ ಹಂತದಲ್ಲಿ ಬೆಳೆಗೆ ಹೆಚ್ಚು ನೀರು ಬೇಕಿಲ್ಲ; ಹೆಚ್ಚು ನೀರು ಹಣ್ಣಾಗುವುದನ್ನು ತಡಮಾಡಬಹುದು."),
            "prePlant": B("The crop is not planted yet.", "ಬೆಳೆ ಇನ್ನೂ ಬಿತ್ತಿಲ್ಲ.")}[ctx["stage"]]
    T("plant_growth", B("Plant growth", "ಗಿಡದ ಬೆಳವಣಿಗೆ"), grow, trend, "estimated")
    hl = base["levels"]["heat"]
    T("crop_stress", B("Crop stress", "ಬೆಳೆಯ ಒತ್ತಡ"),
      B("Water stress may change with this choice, but heat stress does not. Heat risk is " + {"low": "low", "moderate": "moderate", "high": "high"}[hl] + ".",
        "ಈ ಆಯ್ಕೆಯಿಂದ ನೀರಿನ ಒತ್ತಡ ಬದಲಾಗಬಹುದು, ಆದರೆ ಬಿಸಿಲಿನ ಒತ್ತಡ ಬದಲಾಗುವುದಿಲ್ಲ. ಬಿಸಿಲಿನ ಅಪಾಯ " + {"low": "ಕಡಿಮೆ", "moderate": "ಮಧ್ಯಮ", "high": "ಹೆಚ್ಚು"}[hl] + ".") if reliable else
      B("Crop stress cannot be judged reliably with the current information.", "ಈಗಿರುವ ಮಾಹಿತಿಯಿಂದ ಬೆಳೆಯ ಒತ್ತಡವನ್ನು ವಿಶ್ವಾಸಾರ್ಹವಾಗಿ ಹೇಳಲಾಗದು."),
      trend, "estimated")
    n = ctx["yield_records"]
    T("yield", B("Expected yield", "ನಿರೀಕ್ಷಿತ ಇಳುವರಿ"),
      B(f"We cannot give a yield number. The model is not calibrated on yield data" + (f", even though you have {n} past harvest record(s) saved." if n else " and there are no past harvest records for this farm."),
        f"ಇಳುವರಿ ಸಂಖ್ಯೆ ನೀಡಲಾಗದು. ಮಾದರಿಯನ್ನು ಇಳುವರಿ ಮಾಹಿತಿಯಿಂದ ಮಾಪನ ಮಾಡಿಲ್ಲ" + (f"; ನೀವು {n} ಹಿಂದಿನ ಕೊಯ್ಲು ದಾಖಲೆ(ಗಳನ್ನು) ಉಳಿಸಿದ್ದರೂ ಸಹ." if n else " ಮತ್ತು ಈ ಜಮೀನಿಗೆ ಹಿಂದಿನ ಕೊಯ್ಲು ದಾಖಲೆಗಳಿಲ್ಲ.")),
      "unknown", "none")
    return out


def _actions(preset: str, ctx: dict, base: dict, reliable: bool, iv: dict, wd: str) -> list[dict]:
    a: list[dict] = []
    add = lambda key, icon, title, text: a.append({"key": key, "icon": icon, "title": title, "text": text})
    sm, _ = ctx["moisture"]
    band = moisture_band(sm)
    if sm is None or preset == "inspect":
        add("check_soil_moisture", "💧", B("Check soil moisture", "ಮಣ್ಣಿನ ತೇವಾಂಶ ನೋಡಿ"),
            B("Dig a little at root depth and squeeze the soil. If it crumbles and feels dry, the crop needs water; if it holds shape and feels damp, wait.",
              "ಬೇರಿನ ಆಳದಲ್ಲಿ ಸ್ವಲ್ಪ ಅಗೆದು ಮಣ್ಣನ್ನು ಹಿಸುಕಿ ನೋಡಿ. ಪುಡಿಯಾಗಿ ಒಣಗಿದ್ದರೆ ಬೆಳೆಗೆ ನೀರು ಬೇಕು; ಆಕಾರ ಹಿಡಿದು ತೇವವಿದ್ದರೆ ಕಾಯಿರಿ."))
    sat = ctx["latest"]
    weak = bool(sat and (sat.get("pct_stress") or 0) >= 10)
    if preset == "inspect" or weak or base["levels"]["heat"] != "low" or base["levels"]["water"] == "high":
        add("inspect_leaves", "🍃", B("Inspect the crop leaves", "ಬೆಳೆಯ ಎಲೆಗಳನ್ನು ಪರಿಶೀಲಿಸಿ"),
            B("Look for curling, yellowing or dry leaf tips, and walk to any weak patch shown on the map. A satellite reading alone cannot tell the cause.",
              "ಎಲೆ ಸುರುಳಿಯಾಗುವುದು, ಹಳದಿಯಾಗುವುದು ಅಥವಾ ತುದಿ ಒಣಗುವುದನ್ನು ನೋಡಿ, ನಕ್ಷೆಯಲ್ಲಿ ತೋರಿಸಿದ ದುರ್ಬಲ ಭಾಗಕ್ಕೆ ಹೋಗಿ ನೋಡಿ. ಉಪಗ್ರಹ ಅಳತೆಯೊಂದೇ ಕಾರಣ ಹೇಳಲಾರದು."))
    if ctx["fc_ok"]:
        add("monitor_rain", "🌧", B("Watch the coming rain", "ಬರುವ ಮಳೆಯನ್ನು ಗಮನಿಸಿ"),
            B(f"The forecast shows about {mm(ctx['rain3'])} mm in the next 3 days and {mm(ctx['rain7'])} mm in 7 days. Forecasts can change, so check again tomorrow.",
              f"ಮುನ್ಸೂಚನೆ ಪ್ರಕಾರ ಮುಂದಿನ 3 ದಿನಗಳಲ್ಲಿ ಸುಮಾರು {mm(ctx['rain3'])} ಮಿ.ಮೀ ಮತ್ತು 7 ದಿನಗಳಲ್ಲಿ {mm(ctx['rain7'])} ಮಿ.ಮೀ ಮಳೆ. ಮುನ್ಸೂಚನೆ ಬದಲಾಗಬಹುದು, ನಾಳೆ ಮತ್ತೆ ನೋಡಿ."))
    needs = iv.get("needed") in ("soon", "plan", "check_first")
    if preset in ("rain", "both") and band in ("good", "wet"):
        add("drain_water", "🚰", B("Keep drainage clear", "ನೀರು ಹೊರಹೋಗುವ ದಾರಿ ಸರಿಯಾಗಿಡಿ"),
            B("The soil is already damp, so extra rain can collect in low parts of the field. Keep drains open.", "ಮಣ್ಣು ಈಗಾಗಲೇ ಒದ್ದೆಯಾಗಿದೆ, ಆದ್ದರಿಂದ ಹೆಚ್ಚುವರಿ ಮಳೆ ಹೊಲದ ತಗ್ಗು ಭಾಗಗಳಲ್ಲಿ ನಿಲ್ಲಬಹುದು. ಕಾಲುವೆಗಳನ್ನು ತೆರೆದಿಡಿ."))
    if iv.get("needed") in ("no", "wait") or band in ("good", "wet") or (preset == "both" and wd != "lower") or (preset == "water" and wd == "same"):
        add("avoid_extra_irrigation", "🚫", B("Avoid unnecessary irrigation", "ಅನಾವಶ್ಯಕ ನೀರಾವರಿ ಬೇಡ"),
            B("Extra water costs money and pumping time and can harm roots in wet soil. Irrigate only after the soil check shows the soil is dry.", "ಹೆಚ್ಚು ನೀರಿಗೆ ಹಣ, ಪಂಪ್ ಸಮಯ ಖರ್ಚಾಗುತ್ತದೆ ಮತ್ತು ಒದ್ದೆ ಮಣ್ಣಿನಲ್ಲಿ ಬೇರಿಗೆ ಹಾನಿಯಾಗಬಹುದು. ಮಣ್ಣು ಒಣಗಿದೆ ಎಂದು ಪರೀಕ್ಷೆಯಲ್ಲಿ ಕಂಡ ನಂತರವೇ ನೀರು ಹಾಕಿ."))
    if needs and preset != "inspect" and ctx["farm"]["irrigation_type"] != "rainfed":
        vol = iv.get("volume_text") or iv.get("headline")
        add("plan_irrigation", "🚿", B("Plan irrigation after checking the soil", "ಮಣ್ಣು ಪರೀಕ್ಷಿಸಿದ ನಂತರ ನೀರಾವರಿ ಯೋಜಿಸಿ"), vol)
    if preset == "delay_irrigation" and needs:
        add("dont_delay_long", "⏱", B("Do not delay for long", "ಹೆಚ್ಚು ಕಾಲ ಮುಂದೂಡಬೇಡಿ"),
            B("If the soil check shows dry soil and no rain is coming, irrigate within the next few days.", "ಮಣ್ಣು ಒಣಗಿರುವುದು ಕಂಡುಬಂದರೆ ಮತ್ತು ಮಳೆ ಬರುವ ಸೂಚನೆ ಇಲ್ಲದಿದ್ದರೆ ಮುಂದಿನ ಕೆಲವು ದಿನಗಳಲ್ಲಿ ನೀರು ಹಾಕಿ."))
    gaps = _gaps(ctx)
    if gaps and (not reliable or "soil_values" in gaps):
        add("update_farm_info", "✎", B("Update your farm information", "ನಿಮ್ಮ ಜಮೀನಿನ ಮಾಹಿತಿ ನವೀಕರಿಸಿ"),
            B("Add the missing details (" + ", ".join(GAP_LABEL[g]["en"].lower() for g in gaps) + ") to get a clearer answer next time.",
              "ಮುಂದಿನ ಬಾರಿ ಸ್ಪಷ್ಟ ಉತ್ತರಕ್ಕಾಗಿ ಬಿಟ್ಟುಹೋದ ವಿವರಗಳನ್ನು (" + ", ".join(GAP_LABEL[g]["kn"] for g in gaps) + ") ಸೇರಿಸಿ."))
    return a[:6]


def _warnings(preset: str, ctx: dict, base: dict, reliable: bool) -> list[dict]:
    w = [B("This is a 'what if' prediction from a model, not something that has happened. Real rain or irrigation may give different results.",
           "ಇದು ಮಾದರಿಯ 'ಒಂದು ವೇಳೆ' ಮುನ್ಸೂಚನೆ, ನಡೆದ ಸಂಗತಿ ಅಲ್ಲ. ನಿಜವಾದ ಮಳೆ ಅಥವಾ ನೀರಾವರಿಯಿಂದ ಬೇರೆ ಫಲಿತಾಂಶ ಬರಬಹುದು."),
         B("The model is not calibrated on yield data, so it shows direction, not guaranteed results.", "ಮಾದರಿಯನ್ನು ಇಳುವರಿ ಮಾಹಿತಿಯಿಂದ ಮಾಪನ ಮಾಡಿಲ್ಲ, ಆದ್ದರಿಂದ ಇದು ದಿಕ್ಕನ್ನು ತೋರಿಸುತ್ತದೆ, ಖಾತರಿಯ ಫಲಿತಾಂಶವನ್ನಲ್ಲ.")]
    if mode_for(ctx["farm"]) == "satellite":
        w.append(B("This model was built for the early growth period. For an older crop, also look at the satellite crop health and your own field visit.",
                   "ಈ ಮಾದರಿಯನ್ನು ಆರಂಭಿಕ ಬೆಳವಣಿಗೆಯ ಅವಧಿಗೆ ರೂಪಿಸಲಾಗಿದೆ. ಬೆಳೆದ ಬೆಳೆಗೆ ಉಪಗ್ರಹ ಬೆಳೆ ಆರೋಗ್ಯ ಮತ್ತು ನಿಮ್ಮ ಸ್ವಂತ ಹೊಲ ಭೇಟಿಯನ್ನೂ ನೋಡಿ."))
    if ctx["wx_kind"] == "synthetic" or (ctx["latest"] and ctx["latest"].get("source") == "synthetic"):
        w.append(B("Some of the data shown here is SYNTHETIC DEMO data. It is not a real observation of your field.", "ಇಲ್ಲಿ ತೋರಿಸಿದ ಕೆಲವು ಮಾಹಿತಿ ಡೆಮೊ ಕೃತಕ ಮಾಹಿತಿ (SYNTHETIC DEMO). ಅದು ನಿಮ್ಮ ಹೊಲದ ನಿಜವಾದ ಅಳತೆ ಅಲ್ಲ."))
    if reliable and base["model_confidence"] < .5:
        w.append(B("Confidence is low because some information is missing, so treat this as a rough guide.", "ಕೆಲವು ಮಾಹಿತಿ ಇಲ್ಲದ ಕಾರಣ ವಿಶ್ವಾಸ ಕಡಿಮೆ; ಇದನ್ನು ಸ್ಥೂಲ ಮಾರ್ಗದರ್ಶನವೆಂದು ಮಾತ್ರ ಪರಿಗಣಿಸಿ."))
    if ctx["latest"] and (ctx["latest"].get("pct_stress") or 0) >= 10:
        w.append(B("Satellite greenness alone cannot confirm a disease or pest. Please inspect the field.", "ಉಪಗ್ರಹದ ಹಸಿರು ಅಳತೆಯೊಂದೇ ರೋಗ ಅಥವಾ ಕೀಟ ಇದೆ ಎಂದು ದೃಢಪಡಿಸಲಾರದು. ದಯವಿಟ್ಟು ಹೊಲವನ್ನು ಪರಿಶೀಲಿಸಿ."))
    if preset in ("rain", "both"):
        w.append(B("Heavy rain can also harm a crop through waterlogging, wind or washing away soil; more rain is not always better.", "ಭಾರೀ ಮಳೆಯಿಂದ ನೀರು ನಿಲ್ಲುವುದು, ಗಾಳಿ ಅಥವಾ ಮಣ್ಣು ಕೊಚ್ಚಿಹೋಗುವುದರಿಂದಲೂ ಬೆಳೆಗೆ ಹಾನಿಯಾಗಬಹುದು; ಹೆಚ್ಚು ಮಳೆ ಯಾವಾಗಲೂ ಒಳ್ಳೆಯದಲ್ಲ."))
    return w


def _why(ctx: dict, base: dict) -> list[dict]:
    f = ctx["farm"]
    crop, stage = _names(ctx)
    out = [{"text": B(f"Crop: {crop['en']}, planted {f['planting_date']:%d %b %Y} ({ctx['day']} days ago), {stage['en']} stage.", f"ಬೆಳೆ: {crop['kn']}, {f['planting_date']:%d %b %Y} ರಂದು ಬಿತ್ತಿದ್ದು ({ctx['day']} ದಿನ ಹಿಂದೆ), {stage['kn']}."), "type": "entered"},
           {"text": B(f"Irrigation method: {f['irrigation_type']}; area {f['area_ha']:.2f} ha.", f"ನೀರಾವರಿ ವಿಧಾನ: {f['irrigation_type']}; ವಿಸ್ತೀರ್ಣ {f['area_ha']:.2f} ಹೆ."), "type": "entered"}]
    sm, src = ctx["moisture"]
    out.append({"text": B(f"Soil moisture {sm:.0f}%.", f"ಮಣ್ಣಿನ ತೇವಾಂಶ {sm:.0f}%."), "type": SRC[src]} if sm is not None else {"text": B("Soil moisture: not measured.", "ಮಣ್ಣಿನ ತೇವಾಂಶ: ಅಳೆದಿಲ್ಲ."), "type": "none"})
    out.append({"text": B(f"Soil values entered or tested: {ctx['soil_known']} of 8 (pH, carbon, nutrients, texture).", f"ನಮೂದಿಸಿದ ಅಥವಾ ಪರೀಕ್ಷಿಸಿದ ಮಣ್ಣಿನ ಮೌಲ್ಯಗಳು: 8 ರಲ್ಲಿ {ctx['soil_known']} (pH, ಇಂಗಾಲ, ಪೋಷಕಾಂಶ, ಮಣ್ಣಿನ ರಚನೆ)."), "type": "entered" if ctx["soil_known"] else "none"})
    if ctx["wx_kind"] != "none":
        w = ctx["wx"]
        out.append({"text": B(f"Last 14 days: {mm(w['rain14'])} mm rain; average highest temperature of the last 7 days {w['tmax7']:.0f}°C.", f"ಕಳೆದ 14 ದಿನ: {mm(w['rain14'])} ಮಿ.ಮೀ ಮಳೆ; ಕಳೆದ 7 ದಿನಗಳ ಸರಾಸರಿ ಗರಿಷ್ಠ ತಾಪಮಾನ {w['tmax7']:.0f}°C."),
                    "type": "synthetic" if ctx["wx_kind"] == "synthetic" else "observed"})
    if ctx["fc_ok"]:
        out.append({"text": B(f"Next 7 days: about {mm(ctx['rain7'])} mm rain forecast.", f"ಮುಂದಿನ 7 ದಿನ: ಸುಮಾರು {mm(ctx['rain7'])} ಮಿ.ಮೀ ಮಳೆ ಮುನ್ಸೂಚನೆ."), "type": "forecast"})
    sp = _sat_phrase(ctx)
    out.append({"text": sp[0], "type": sp[1]} if sp else {"text": B("No usable satellite reading.", "ಬಳಸಬಹುದಾದ ಉಪಗ್ರಹ ಅಳತೆ ಇಲ್ಲ."), "type": "none"})
    out.append({"text": B("The what-if numbers come from the project's early-risk model with the assumptions you chose; they are predictions.", "'ಒಂದು ವೇಳೆ' ಸಂಖ್ಯೆಗಳು ನೀವು ಆರಿಸಿದ ಊಹೆಗಳೊಂದಿಗೆ ಯೋಜನೆಯ ಆರಂಭಿಕ-ಅಪಾಯ ಮಾದರಿಯಿಂದ ಬಂದವು; ಅವು ಮುನ್ಸೂಚನೆಗಳು."), "type": "estimated"})
    return out


def _headline(preset: str, reliable: bool, crop: dict, ex: dict, iv: dict) -> dict:
    if not reliable:
        return INSUFFICIENT
    d = ex["direction"]
    tail = B(" Check the soil by hand before you decide.", " ನಿರ್ಧರಿಸುವ ಮೊದಲು ಕೈಯಿಂದ ಮಣ್ಣನ್ನು ಪರೀಕ್ಷಿಸಿ.")
    return B(ex["summary"]["en"] + tail["en"], ex["summary"]["kn"] + tail["kn"]) if preset != "inspect" else ex["summary"]


def _tech(base: dict, sc: Optional[dict], preset: str, ctx: dict, iv: dict) -> dict:
    pick = lambda r: {k: round(r[k], 3) if isinstance(r[k], float) else r[k] for k in ("establishment_probability", "overall_risk", "overall_level", "water_risk", "heat_risk", "model_confidence")} if r else None
    return {"baseline": pick(base), "scenario": pick(sc), "assumptions": ADJ.get(preset) or ({"irrigation": "none"} if preset == "delay_irrigation" else {}),
            "calibrated": False, "model": "early_risk (domain.py), not calibrated on yield data",
            "weather_source": ctx["wx_kind"], "forecast_status": ctx["fc"].get("status"),
            "irrigation": {k: iv.get(k) for k in ("status", "needed", "et0_mm", "kc", "etc_mm", "effective_rain_mm", "deficit_mm", "efficiency", "litres", "rain_next3_mm") if k in iv},
            "moisture_scale": "8% = very dry, about 32% = full (same scale as the model)"}


# ------------------------------------------------------------------------------------------------------------------------ public API
def _farm_block(ctx: dict) -> dict:
    f = ctx["farm"]
    crop, stage = _names(ctx)
    return {"id": str(f["id"]), "name": f["name"], "crop_type": f["crop_type"], "crop_name": crop, "stage": ctx["stage"], "stage_name": stage, "days_after_planting": ctx["day"],
            "area_ha": f["area_ha"], "irrigation_type": f["irrigation_type"]}


def _confidence(base: dict, reliable: bool) -> dict:
    c = base["model_confidence"]
    k = "low" if (c < .4 or not reliable) else "medium" if c < .65 else "high"
    return {"level": k, "label": {"low": B("Low", "ಕಡಿಮೆ"), "medium": B("Medium", "ಮಧ್ಯಮ"), "high": B("High", "ಹೆಚ್ಚು")}[k]}


def _iv(ctx: dict) -> dict:
    return farm_brain.irrigation_view(ctx["farm"], ctx["fc"], ctx["moisture"], ctx["now"].date())


def build(farm: dict, preset: str, ctx: Optional[dict] = None) -> dict:
    if preset not in PRESETS:
        raise ValueError("unknown preset")
    ctx = ctx or gather(farm)
    base, sc = _model(farm, ctx, preset)
    reliable = _reliable(ctx, base)
    iv = _iv(ctx)
    crop, _ = _names(ctx)
    cur_key = _status(base["overall_level"], reliable, ctx["latest"], base["model_confidence"])
    exp = _expected(preset, ctx, base, sc, reliable, iv)
    wd = _word(base, sc, "water_risk") if (sc is not None and reliable) else "same"
    exp_key = None
    if reliable and sc is not None:
        exp_key = _status(sc["overall_level"], True, ctx["latest"], sc["model_confidence"])
    elif reliable and preset == "inspect":
        exp_key = "check_field"
    gaps = _gaps(ctx)
    actions = _actions(preset, ctx, base, reliable, iv, wd)
    if not reliable:
        actions = [a for a in actions if a["key"] in ("update_farm_info", "check_soil_moisture", "inspect_leaves")]
        if not any(a["key"] == "check_soil_moisture" for a in actions):
            actions.insert(0, {"key": "check_soil_moisture", "icon": "💧", "title": B("Check soil moisture", "ಮಣ್ಣಿನ ತೇವಾಂಶ ನೋಡಿ"),
                               "text": B("Dig a little at root depth and squeeze the soil to feel how dry or damp it is.", "ಬೇರಿನ ಆಳದಲ್ಲಿ ಸ್ವಲ್ಪ ಅಗೆದು ಮಣ್ಣನ್ನು ಹಿಸುಕಿ ಎಷ್ಟು ಒಣ ಅಥವಾ ತೇವ ಇದೆ ಎಂದು ನೋಡಿ.")})
    return {"kind": "scenario", "preset": preset, "preset_name": PRESET_NAME[preset], "generated_at": ctx["now"].isoformat(), "farm": _farm_block(ctx),
            "reliable": reliable, "insufficient": INSUFFICIENT if not reliable else None,
            "status": {"key": cur_key, **STATUS[cur_key]}, "expected_status": ({"key": exp_key, **STATUS[exp_key]} if exp_key else None),
            "headline": _headline(preset, reliable, crop, exp, iv), "confidence": _confidence(base, reliable),
            "sections": {"current": _current(ctx, base, reliable), "selected": _selected(preset, ctx), "expected": exp,
                         "impact": _impact(preset, ctx, base, sc, reliable, wd), "actions": actions, "warning": _warnings(preset, ctx, base, reliable), "why": _why(ctx, base)},
            "data_kinds": {"prediction": B("Prediction: what the model expects if the chosen thing happens.", "ಮುನ್ಸೂಚನೆ: ನೀವು ಆರಿಸಿದ್ದು ನಡೆದರೆ ಮಾದರಿ ನಿರೀಕ್ಷಿಸುವುದು."),
                           "observed": B("Observed: what is recorded for your farm now (labelled by source).", "ದಾಖಲೆ: ಈಗ ನಿಮ್ಮ ಜಮೀನಿಗೆ ದಾಖಲಾಗಿರುವುದು (ಮೂಲದೊಂದಿಗೆ).")},
            "evidence_labels": EVIDENCE, "data_gaps": gaps, "data_gap_labels": [GAP_LABEL[g] for g in gaps],
            "technical": _tech(base, sc, preset, ctx, iv),
            "disclaimer": B("Model-based scenario, not a guarantee of future crop performance.", "ಮಾದರಿ ಆಧಾರಿತ ಸನ್ನಿವೇಶ; ಭವಿಷ್ಯದ ಬೆಳೆ ಫಲಿತಾಂಶಕ್ಕೆ ಖಾತರಿ ಅಲ್ಲ.")}


_DIR_TEXT = {"lower": B("Water stress may be lower", "ನೀರಿನ ಒತ್ತಡ ಕಡಿಮೆಯಾಗಬಹುದು"), "same": B("About the same as now", "ಈಗಿನಷ್ಟೇ ಇರಬಹುದು"), "higher": B("Water stress may be higher", "ನೀರಿನ ಒತ್ತಡ ಹೆಚ್ಚಾಗಬಹುದು"),
             "unknown": B("Cannot say reliably", "ವಿಶ್ವಾಸಾರ್ಹವಾಗಿ ಹೇಳಲಾಗದು")}


def compare(farm: dict) -> dict:
    ctx = gather(farm)
    base = early_risk(_mfarm(farm, ctx), ctx["wx"], {})
    reliable = _reliable(ctx, base)
    iv = _iv(ctx)
    cur_key = _status(base["overall_level"], reliable, ctx["latest"], base["model_confidence"])
    cur = _current(ctx, base, reliable)
    rows = [{"preset": "now", "name": B("Current field condition", "ಈಗಿನ ಹೊಲದ ಸ್ಥಿತಿ"), "kind": "observed", "status": {"key": cur_key, **STATUS[cur_key]},
             "direction": None, "text": cur["summary"]}]
    dirs: dict[str, str] = {}
    for p in ("rain", "water", "delay_irrigation", "both"):
        b, sc = _model(farm, ctx, p)
        d = _word(b, sc, "water_risk") if reliable else "unknown"
        dirs[p] = d
        ex = _expected(p, ctx, b, sc, reliable, iv)
        k = _status(sc["overall_level"], reliable, ctx["latest"], sc["model_confidence"])
        rows.append({"preset": p, "name": {"rain": B("After additional rainfall", "ಹೆಚ್ಚುವರಿ ಮಳೆಯ ನಂತರ"), "water": B("After full irrigation", "ಪೂರ್ಣ ನೀರಾವರಿಯ ನಂತರ"),
                                           "delay_irrigation": B("After delayed irrigation", "ನೀರಾವರಿ ಮುಂದೂಡಿದ ನಂತರ"), "both": B("After rainfall and irrigation together", "ಮಳೆ ಮತ್ತು ನೀರಾವರಿ ಒಟ್ಟಿಗೆ ಆದ ನಂತರ")}[p],
                     "kind": "prediction", "status": {"key": k, **STATUS[k]}, "direction": {"key": d, **_DIR_TEXT[d]}, "text": ex["summary"]})
    if not reliable:
        para = INSUFFICIENT
    else:
        dry = ctx["moisture"][0] is None or moisture_band(ctx["moisture"][0]) in ("low", "medium")
        en = ("Without additional irrigation, your soil may continue losing moisture. " if dirs["delay_irrigation"] == "higher" or dry else
              "Without additional irrigation, your soil moisture may stay about the same for now. ")
        kn = ("ಹೆಚ್ಚುವರಿ ನೀರಾವರಿ ಇಲ್ಲದಿದ್ದರೆ ನಿಮ್ಮ ಮಣ್ಣು ತೇವಾಂಶ ಕಳೆದುಕೊಳ್ಳುತ್ತಲೇ ಇರಬಹುದು. " if dirs["delay_irrigation"] == "higher" or dry else
              "ಹೆಚ್ಚುವರಿ ನೀರಾವರಿ ಇಲ್ಲದಿದ್ದರೂ ಸದ್ಯಕ್ಕೆ ಮಣ್ಣಿನ ತೇವಾಂಶ ಹೆಚ್ಚುಕಡಿಮೆ ಈಗಿನಷ್ಟೇ ಇರಬಹುದು. ")
        en += "If enough rain arrives, the crop may receive extra water and face less stress. " if dirs["rain"] == "lower" else "Extra rain would make little difference to the water stress. "
        kn += "ಸಾಕಷ್ಟು ಮಳೆ ಬಂದರೆ ಬೆಳೆಗೆ ಹೆಚ್ಚುವರಿ ನೀರು ಸಿಕ್ಕಿ ಒತ್ತಡ ಕಡಿಮೆಯಾಗಬಹುದು. " if dirs["rain"] == "lower" else "ಹೆಚ್ಚುವರಿ ಮಳೆಯಿಂದ ನೀರಿನ ಒತ್ತಡದಲ್ಲಿ ಹೆಚ್ಚು ವ್ಯತ್ಯಾಸ ಆಗದು. "
        en += "If rain does not arrive, check the soil moisture by hand before you decide to irrigate."
        kn += "ಮಳೆ ಬರದಿದ್ದರೆ ನೀರು ಹಾಕುವ ನಿರ್ಧಾರಕ್ಕೆ ಮೊದಲು ಕೈಯಿಂದ ಮಣ್ಣಿನ ತೇವಾಂಶ ಪರೀಕ್ಷಿಸಿ."
        para = B(en, kn)
    gaps = _gaps(ctx)
    return {"kind": "compare", "preset": "compare", "generated_at": ctx["now"].isoformat(), "farm": _farm_block(ctx), "reliable": reliable,
            "insufficient": INSUFFICIENT if not reliable else None, "status": {"key": cur_key, **STATUS[cur_key]}, "headline": para, "confidence": _confidence(base, reliable),
            "rows": rows, "sections": {"current": cur, "warning": _warnings("compare", ctx, base, reliable), "why": _why(ctx, base),
                                       "actions": _actions("inspect" if not reliable else "delay_irrigation", ctx, base, reliable, iv, dirs.get("delay_irrigation", "same"))[:4]},
            "data_kinds": {"prediction": B("Prediction rows show what the model expects.", "ಮುನ್ಸೂಚನೆ ಸಾಲುಗಳು ಮಾದರಿ ನಿರೀಕ್ಷಿಸುವುದನ್ನು ತೋರಿಸುತ್ತವೆ."),
                           "observed": B("The first row is what is recorded for your farm now.", "ಮೊದಲ ಸಾಲು ಈಗ ನಿಮ್ಮ ಜಮೀನಿಗೆ ದಾಖಲಾಗಿರುವುದು.")},
            "evidence_labels": EVIDENCE, "data_gaps": gaps, "data_gap_labels": [GAP_LABEL[g] for g in gaps],
            "technical": {"baseline": _tech(base, None, "compare", ctx, iv)["baseline"], "model": "early_risk (domain.py), not calibrated on yield data", "calibrated": False},
            "disclaimer": B("Model-based scenarios, not a guarantee of future crop performance.", "ಮಾದರಿ ಆಧಾರಿತ ಸನ್ನಿವೇಶಗಳು; ಭವಿಷ್ಯದ ಬೆಳೆ ಫಲಿತಾಂಶಕ್ಕೆ ಖಾತರಿ ಅಲ್ಲ.")}
