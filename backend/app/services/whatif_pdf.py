"""What-if PDF report in English or Kannada.
ReportLab cannot shape Kannada conjuncts, so this uses fpdf2 with HarfBuzz text shaping and the bundled Noto Sans fonts (SIL OFL, see app/assets/fonts).
The Kannada font has no digits or punctuation, so Noto Sans (Latin) is the fallback font for those characters."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from fpdf import FPDF
from fpdf.enums import XPos, YPos

FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"
UI = {
    "title": {"en": "What-if report", "kn": "ಏನಾದರೆ ವರದಿ"},
    "farm": {"en": "Farm", "kn": "ಜಮೀನು"}, "crop": {"en": "Crop", "kn": "ಬೆಳೆ"}, "date": {"en": "Date", "kn": "ದಿನಾಂಕ"},
    "scenario": {"en": "Scenario", "kn": "ಸನ್ನಿವೇಶ"}, "status": {"en": "Status", "kn": "ಸ್ಥಿತಿ"}, "conf": {"en": "Confidence", "kn": "ವಿಶ್ವಾಸ"},
    "A": {"en": "A. Current field condition", "kn": "ಎ. ಈಗಿನ ಹೊಲದ ಸ್ಥಿತಿ"}, "B": {"en": "B. Selected scenario", "kn": "ಬಿ. ಆಯ್ಕೆ ಮಾಡಿದ ಸನ್ನಿವೇಶ"},
    "C": {"en": "C. Expected changes (prediction)", "kn": "ಸಿ. ನಿರೀಕ್ಷಿತ ಬದಲಾವಣೆಗಳು (ಮುನ್ಸೂಚನೆ)"}, "D": {"en": "D. Impact on the crop", "kn": "ಡಿ. ಬೆಳೆಯ ಮೇಲೆ ಪರಿಣಾಮ"},
    "E": {"en": "E. Recommended actions", "kn": "ಇ. ಶಿಫಾರಸು ಮಾಡಿದ ಕ್ರಮಗಳು"}, "F": {"en": "F. Important warning", "kn": "ಎಫ್. ಮುಖ್ಯ ಎಚ್ಚರಿಕೆ"},
    "G": {"en": "G. Why this recommendation", "kn": "ಜಿ. ಈ ಶಿಫಾರಸು ಏಕೆ"}, "tech": {"en": "Technical details", "kn": "ತಾಂತ್ರಿಕ ವಿವರಗಳು"},
    "foot": {"en": "Model-based what-if, not a guarantee. Values marked SYNTHETIC DEMO are not real observations.", "kn": "ಮಾದರಿ ಆಧಾರಿತ 'ಏನಾದರೆ' ಲೆಕ್ಕ, ಖಾತರಿ ಅಲ್ಲ. SYNTHETIC DEMO ಎಂದು ಗುರುತಿಸಿದ ಮೌಲ್ಯಗಳು ನಿಜವಾದ ಅಳತೆಗಳಲ್ಲ."},
    "rows": {"en": "Scenario comparison", "kn": "ಸನ್ನಿವೇಶಗಳ ಹೋಲಿಕೆ"},
}
TYPE_TAG = {"measured": ("measured", "ಅಳತೆ"), "satellite": ("satellite", "ಉಪಗ್ರಹ"), "synthetic": ("SYNTHETIC DEMO", "ಡೆಮೊ ಕೃತಕ"), "observed": ("record", "ದಾಖಲೆ"),
            "forecast": ("forecast", "ಮುನ್ಸೂಚನೆ"), "entered": ("entered", "ನಮೂದಿಸಿದ್ದು"), "estimated": ("estimate", "ಅಂದಾಜು"), "none": ("n/a", "ಲಭ್ಯವಿಲ್ಲ")}
TREND = {"better": ("better", "ಉತ್ತಮ"), "same": ("same", "ಅದೇ"), "worse": ("worse", "ಹದಗೆಡಬಹುದು"), "unknown": ("unknown", "ಗೊತ್ತಿಲ್ಲ")}


class _Pdf(FPDF):
    def __init__(self, lang: str):
        super().__init__(format="A4")
        self.lang = lang
        self.add_font("NS", "", str(FONTS / "NotoSans-Regular.ttf"))
        self.add_font("NS", "B", str(FONTS / "NotoSans-Bold.ttf"))
        self.add_font("NK", "", str(FONTS / "NotoSansKannada-Regular.ttf"))
        self.add_font("NK", "B", str(FONTS / "NotoSansKannada-Bold.ttf"))
        self.main = "NK" if lang == "kn" else "NS"
        self.set_text_shaping(True)
        self.set_fallback_fonts(["NS"])
        self.set_auto_page_break(True, 18)
        self.set_margins(16, 16, 16)

    def footer(self):
        self.set_y(-14)
        self.set_font(self.main, "", 7.5)
        self.set_text_color(110)
        self.multi_cell(0, 4, UI["foot"][self.lang], align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)


def build_pdf(result: dict, lang: str, created: dt.datetime | None = None) -> bytes:
    lang = "kn" if lang == "kn" else "en"
    p = _Pdf(lang)
    p.add_page()
    T = lambda b: b[lang] if isinstance(b, dict) else str(b)
    def h(text: str):
        p.ln(2)
        p.set_font(p.main, "B", 12)
        p.set_text_color(30, 90, 40)
        p.multi_cell(0, 7, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        p.set_text_color(20)
    def para(text: str, size: float = 10, bold: bool = False):
        p.set_font(p.main, "B" if bold else "", size)
        p.multi_cell(0, 5.6, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    def bullet(text: str, tag: str | None = None):
        p.set_font(p.main, "", 10)
        p.set_x(20)
        p.multi_cell(0, 5.6, "• " + text + (f"  [{tag}]" if tag else ""), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    f = result["farm"]
    p.set_font(p.main, "B", 18)
    p.set_text_color(20, 70, 30)
    p.multi_cell(0, 10, T(UI["title"]), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    p.set_text_color(20)
    when = (created or dt.datetime.now(dt.timezone.utc)).strftime("%d %b %Y %H:%M UTC")
    para(f"{T(UI['farm'])}: {f['name']}    {T(UI['crop'])}: {T(f['crop_name'])}    {T(UI['date'])}: {when}")
    name = result.get("preset_name") or UI["rows"]
    para(f"{T(UI['scenario'])}: {T(name)}", bold=True)
    st = result["status"]
    para(f"{T(UI['status'])}: {st['icon']} {T(st['label'])}    {T(UI['conf'])}: {T(result['confidence']['label'])}", bold=True)
    p.ln(1)
    para(T(result["headline"]), 11)
    s = result["sections"]
    tag = lambda t: TYPE_TAG.get(t, ("", ""))[0 if lang == "en" else 1]
    h(T(UI["A"]))
    para(T(s["current"]["summary"]), bold=True)
    for x in s["current"]["points"]:
        bullet(T(x["text"]), tag(x["type"]))
    if result["kind"] == "compare":
        h(T(UI["rows"]))
        for r in result["rows"]:
            para(f"{T(r['name'])} — {r['status']['icon']} {T(r['status']['label'])}" + (f" — {T(r['direction'])}" if r.get("direction") else ""), bold=True)
            bullet(T(r["text"]), "prediction" if r["kind"] == "prediction" and lang == "en" else ("ಮುನ್ಸೂಚನೆ" if r["kind"] == "prediction" else tag("observed")))
    else:
        h(T(UI["B"]))
        para(T(s["selected"]["text"]))
        if s["selected"].get("note"):
            para(T(s["selected"]["note"]))
        h(T(UI["C"]))
        para(T(s["expected"]["summary"]), bold=True)
        for x in s["expected"]["points"]:
            bullet(T(x["text"]), tag(x["type"]))
        h(T(UI["D"]))
        for i in s["impact"]:
            bullet(f"{T(i['title'])}: {T(i['text'])} ({TREND[i['trend']][0 if lang == 'en' else 1]})", tag(i["type"]))
    h(T(UI["E"]))
    for a in s["actions"]:
        bullet(f"{T(a['title'])}: {T(a['text'])}")
    h(T(UI["F"]))
    for w in s["warning"]:
        bullet(T(w))
    h(T(UI["G"]))
    for x in s["why"]:
        bullet(T(x["text"]), tag(x["type"]))
    if result["kind"] == "scenario":
        h(T(UI["tech"]))
        t = result["technical"]
        for k in ("baseline", "scenario"):
            if t.get(k):
                para(f"{k}: " + ", ".join(f"{a}={b}" for a, b in t[k].items()), 8.5)
        para(t["model"], 8.5)
    return bytes(p.output())
