"""Farmer-friendly What-if API (/api/whatif). All reads and writes are scoped to the signed-in user in SQL.
Results come from services/whatif.py (existing engines + the farm's stored data); nothing is invented here."""
from __future__ import annotations

import logging
from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ..ai import llm_service
from ..ai.llm_service import LLMError
from ..audit import audit
from ..db import jsonb, q_all, q_exec, q_one, transaction
from ..deps import current_user, rate_limit
from ..services import whatif as engine
from ..services.whatif_pdf import build_pdf

log = logging.getLogger("agriagent.whatif")
router = APIRouter(prefix="/api/whatif", tags=["whatif"])
Lang = Literal["en", "kn"]


class AnalyzeIn(BaseModel):
    farm_id: UUID
    preset: Literal["rain", "water", "both", "delay_irrigation", "inspect"]
    lang: Lang = "en"


class CompareIn(BaseModel):
    farm_id: UUID
    lang: Lang = "en"


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    lang: Lang = "en"


class FeedbackIn(BaseModel):
    helpful: bool
    note: Optional[str] = Field(default=None, max_length=500)


class PrefsIn(BaseModel):
    speak_results: Optional[bool] = None
    show_technical: Optional[bool] = None
    language: Optional[Lang] = None


def _farm(user: dict, farm_id: UUID) -> dict:
    f = q_one("SELECT * FROM farms WHERE id=%s AND user_id=%s", (str(farm_id), user["id"]))
    if not f:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Farm not found")
    return f


def _run(user: dict, run_id: UUID) -> dict:
    r = q_one("SELECT * FROM whatif_runs WHERE id=%s AND user_id=%s", (str(run_id), user["id"]))
    if not r:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Scenario run not found")
    return r


def _save(user: dict, farm: dict, res: dict, lang: str) -> dict:
    with transaction() as cur:
        row = cur.execute("""INSERT INTO whatif_runs (user_id, farm_id, farm_name, crop_type, kind, preset, lang, status_key, reliable, assumptions, result)
                             VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id, created_at""",
                          (user["id"], str(farm["id"]), farm["name"], farm["crop_type"], res["kind"], res["preset"], lang, res["status"]["key"], res["reliable"],
                           jsonb(res.get("technical", {}).get("assumptions") or {}), jsonb(res))).fetchone()
        for i, a in enumerate(res["sections"].get("actions", [])):
            cur.execute("INSERT INTO whatif_recommendations (run_id, position, action_key, title, detail) VALUES (%s,%s,%s,%s,%s)",
                        (row["id"], i, a["key"], jsonb(a["title"]), jsonb(a["text"])))
    return {**res, "run_id": str(row["id"]), "created_at": row["created_at"].isoformat(), "lang": lang}


@router.post("/analyze")
def analyze(body: AnalyzeIn, user: dict = Depends(rate_limit("whatif", 30))):
    farm = _farm(user, body.farm_id)
    try:
        res = engine.build(farm, body.preset)
    except Exception:
        log.exception("what-if analysis failed")
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Could not run this scenario right now. Please try again.")
    out = _save(user, farm, res, body.lang)
    audit("whatif.analyze", user["id"], preset=body.preset, farm_id=str(farm["id"]))
    return out


@router.post("/compare")
def compare(body: CompareIn, user: dict = Depends(rate_limit("whatif", 30))):
    farm = _farm(user, body.farm_id)
    try:
        res = engine.compare(farm)
    except Exception:
        log.exception("what-if comparison failed")
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Could not compare scenarios right now. Please try again.")
    return _save(user, farm, res, body.lang)


@router.get("/history")
def history(farm_id: Optional[UUID] = None, limit: int = Query(30, ge=1, le=100), user: dict = Depends(current_user)):
    rows = q_all("""SELECT r.id, r.farm_id, r.farm_name, r.crop_type, r.kind, r.preset, r.lang, r.status_key, r.reliable, r.created_at,
                           r.result->'headline' AS headline, r.result->'preset_name' AS preset_name, r.result->'farm'->'crop_name' AS crop_name
                    FROM whatif_runs r WHERE r.user_id=%s AND (%s::uuid IS NULL OR r.farm_id=%s::uuid) ORDER BY r.created_at DESC LIMIT %s""",
                  (user["id"], str(farm_id) if farm_id else None, str(farm_id) if farm_id else None, limit))
    for r in rows:
        r["id"] = str(r["id"]); r["farm_id"] = str(r["farm_id"]); r["created_at"] = r["created_at"].isoformat()
        r["status"] = {"key": r["status_key"], **engine.STATUS[r["status_key"]]}
        r["recommendations"] = q_all("SELECT action_key, title, detail FROM whatif_recommendations WHERE run_id=%s ORDER BY position", (r["id"],))
    return {"items": rows}


@router.get("/runs/{run_id}")
def get_run(run_id: UUID, user: dict = Depends(current_user)):
    r = _run(user, run_id)
    return {**r["result"], "run_id": str(r["id"]), "created_at": r["created_at"].isoformat(), "lang": r["lang"]}


@router.delete("/runs/{run_id}", status_code=204)
def delete_run(run_id: UUID, user: dict = Depends(current_user)):
    _run(user, run_id)
    q_exec("DELETE FROM whatif_runs WHERE id=%s AND user_id=%s", (str(run_id), user["id"]))
    return Response(status_code=204)


# ---------------------------------------------------------------------------------------------------- follow-up questions
def _intent(q: str) -> str:
    s = q.lower()
    has = lambda *w: any(x in s or x in q for x in w)
    if has("not rain", "no rain", "doesn't rain", "does not rain", "without rain", "ಮಳೆ ಬರದಿದ್ದರೆ", "ಮಳೆ ಬರದಿದ್ದಲ್ಲಿ", "ಮಳೆ ಬಾರದಿದ್ದರೆ"):
        return "no_rain"
    if has("irrigat", "water it", "ನೀರಾವರಿ", "ನೀರು ಹಾಕ", "ನೀರು ಬೇಕ"):
        return "irrigation"
    if has("why", "reason", "ಏಕೆ", "ಯಾಕೆ", "ಕಾರಣ"):
        return "why"
    if has("next", "what should i do", "what do i do", "action", "ಮುಂದೆ", "ಏನು ಮಾಡ"):
        return "next"
    if has("yield", "harvest", "ಇಳುವರಿ"):
        return "yield"
    return "other"


def _answer(res: dict, intent: str, lang: str) -> dict:
    L = lambda b: b[lang]
    s = res["sections"]
    if not res["reliable"]:
        return {"text": engine.INSUFFICIENT[lang], "basis": []}
    if intent == "why":
        pts = [x for x in s["why"] if x["type"] != "none"][:4]
        return {"text": L(res["headline"]) + " " + (" ".join(L(x["text"]) for x in pts)), "basis": [x["type"] for x in pts]}
    if intent == "next":
        return {"text": " ".join(f"{i + 1}. {L(a['title'])}: {L(a['text'])}" for i, a in enumerate(s["actions"][:3])), "basis": ["estimated"]}
    if intent == "irrigation":
        it = next((a for a in s["actions"] if a["key"] in ("plan_irrigation", "avoid_extra_irrigation", "dont_delay_long")), None)
        base = L(it["text"]) if it else {"en": "The stored data does not show a clear need to irrigate right now. Check the soil by hand before you decide.", "kn": "ಈಗ ನೀರಾವರಿ ಬೇಕು ಎಂದು ಸಂಗ್ರಹಿತ ಮಾಹಿತಿ ಸ್ಪಷ್ಟವಾಗಿ ತೋರಿಸುವುದಿಲ್ಲ. ನಿರ್ಧರಿಸುವ ಮೊದಲು ಕೈಯಿಂದ ಮಣ್ಣನ್ನು ಪರೀಕ್ಷಿಸಿ."}[lang]
        return {"text": base, "basis": ["estimated", "forecast"]}
    if intent == "no_rain":
        cur = next((c for c in res["sections"]["current"]["points"] if c["type"] in ("measured", "entered") and "moisture" in c["text"]["en"].lower()), None)
        t = {"en": "If no rain arrives, the soil will keep drying. This is a general expectation, not a forecast. ",
             "kn": "ಮಳೆ ಬರದಿದ್ದರೆ ಮಣ್ಣು ಒಣಗುತ್ತಲೇ ಹೋಗುತ್ತದೆ. ಇದು ಸಾಮಾನ್ಯ ನಿರೀಕ್ಷೆ, ಮುನ್ಸೂಚನೆ ಅಲ್ಲ. "}[lang]
        t += (L(cur["text"]) + " " if cur else "") + {"en": "Check the soil by hand every day or two and irrigate when it is dry at root depth.",
                                                      "kn": "ಪ್ರತಿ ಒಂದೆರಡು ದಿನಕ್ಕೊಮ್ಮೆ ಕೈಯಿಂದ ಮಣ್ಣನ್ನು ಪರೀಕ್ಷಿಸಿ; ಬೇರಿನ ಆಳದಲ್ಲಿ ಒಣಗಿದ್ದರೆ ನೀರು ಹಾಕಿ."}[lang]
        return {"text": t, "basis": ["estimated"]}
    if intent == "yield":
        y = next(i for i in s["impact"] if i["key"] == "yield")
        return {"text": L(y["text"]), "basis": ["none"]}
    return {"text": "", "basis": []}


@router.post("/runs/{run_id}/ask")
def ask(run_id: UUID, body: AskIn, user: dict = Depends(rate_limit("whatif_ask", 20))):
    r = _run(user, run_id)
    res, lang = r["result"], body.lang
    intent = _intent(body.question)
    ans, source = _answer(res, intent, lang), "rules"
    if intent == "other":
        if llm_service.configured() and res["reliable"]:
            ctx = {"headline": res["headline"][lang], "current": [x["text"][lang] + f" ({x['type']})" for x in res["sections"]["current"]["points"]],
                   "actions": [a["title"][lang] + ": " + a["text"][lang] for a in res["sections"]["actions"]], "warnings": [w[lang] for w in res["sections"]["warning"]]}
            sysmsg = ("You answer a farmer's follow-up about a what-if result. Use ONLY the facts given. Do not invent numbers. Say when something is unknown. "
                      "Reply in " + ("Kannada" if lang == "kn" else "English") + ", in short simple sentences. Facts: " + str(ctx))
            try:
                ans, source = {"text": llm_service.complete(sysmsg, [{"role": "user", "content": body.question}]), "basis": ["estimated"]}, "ai"
            except LLMError:
                pass
        if source != "ai":
            ans = {"text": {"en": "I can answer: Why is this happening? What should I do next? Is irrigation necessary? What if it does not rain? Please pick one of these questions.",
                            "kn": "ನಾನು ಇವುಗಳಿಗೆ ಉತ್ತರಿಸಬಲ್ಲೆ: ಇದು ಏಕೆ ಆಗುತ್ತಿದೆ? ಮುಂದೆ ಏನು ಮಾಡಬೇಕು? ನೀರಾವರಿ ಅಗತ್ಯವೇ? ಮಳೆ ಬರದಿದ್ದರೆ ಏನು? ದಯವಿಟ್ಟು ಇವುಗಳಲ್ಲಿ ಒಂದನ್ನು ಕೇಳಿ."}[lang], "basis": []}
    q_exec("INSERT INTO whatif_questions (run_id, user_id, question, answer, lang, source) VALUES (%s,%s,%s,%s,%s,%s)", (str(run_id), user["id"], body.question, ans["text"], lang, source))
    return {"answer": ans["text"], "basis": ans["basis"], "source": source, "intent": intent}


@router.get("/runs/{run_id}/questions")
def questions(run_id: UUID, user: dict = Depends(current_user)):
    _run(user, run_id)
    rows = q_all("SELECT question, answer, lang, source, created_at FROM whatif_questions WHERE run_id=%s AND user_id=%s ORDER BY created_at", (str(run_id), user["id"]))
    for x in rows:
        x["created_at"] = x["created_at"].isoformat()
    return {"items": rows}


@router.post("/runs/{run_id}/feedback", status_code=204)
def feedback(run_id: UUID, body: FeedbackIn, user: dict = Depends(current_user)):
    _run(user, run_id)
    q_exec("""INSERT INTO whatif_feedback (run_id, user_id, helpful, note) VALUES (%s,%s,%s,%s)
              ON CONFLICT (run_id, user_id) DO UPDATE SET helpful=EXCLUDED.helpful, note=EXCLUDED.note""", (str(run_id), user["id"], body.helpful, body.note))
    return Response(status_code=204)


@router.get("/runs/{run_id}/pdf")
def pdf(run_id: UUID, lang: Lang = "en", user: dict = Depends(rate_limit("whatif_pdf", 10))):
    r = _run(user, run_id)
    data = build_pdf(r["result"], lang, r["created_at"])
    audit("whatif.pdf", user["id"], run_id=str(run_id), lang=lang)
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="whatif-{str(run_id)[:8]}-{lang}.pdf"'})


# ---------------------------------------------------------------------------------------------------- preferences
@router.get("/prefs")
def get_prefs(user: dict = Depends(current_user)):
    p = q_one("SELECT speak_results, show_technical FROM whatif_prefs WHERE user_id=%s", (user["id"],)) or {"speak_results": False, "show_technical": False}
    lang = (q_one("SELECT preferred_language FROM users WHERE id=%s", (user["id"],)) or {}).get("preferred_language") or "en"
    return {**p, "language": lang if lang in ("en", "kn") else "en"}


@router.put("/prefs")
def put_prefs(body: PrefsIn, user: dict = Depends(current_user)):
    cur = get_prefs(user)
    sp = cur["speak_results"] if body.speak_results is None else body.speak_results
    st = cur["show_technical"] if body.show_technical is None else body.show_technical
    q_exec("""INSERT INTO whatif_prefs (user_id, speak_results, show_technical, updated_at) VALUES (%s,%s,%s,now())
              ON CONFLICT (user_id) DO UPDATE SET speak_results=EXCLUDED.speak_results, show_technical=EXCLUDED.show_technical, updated_at=now()""", (user["id"], sp, st))
    if body.language:
        q_exec("UPDATE users SET preferred_language=%s WHERE id=%s", (body.language, user["id"]))
    return get_prefs(user)
