# What-if scenarios (farmer-friendly, English / ಕನ್ನಡ)

Page: `/app/whatif` (also embedded in the farm page). Code: `backend/app/services/whatif.py` (engine), `whatif_pdf.py` (PDF), `routers/whatif.py` (API `/api/whatif`), `frontend/src/components/whatif/`.

## What it does
Five scenarios (+30 mm rain, full irrigation, rain + full irrigation, delay irrigation, inspect the field) plus a side-by-side comparison. Each result is plain language in sections A Current condition, B Selected scenario, C Expected changes, D Impact on crop, E Recommended actions, F Warning, G Why (which stored data was used). Percentages appear only under "Technical details". Status is shown as icon + words (Good condition / Needs attention / High risk / Check your field), never colour alone.

## Data honesty
- Uses only the farm's stored data and the existing engines (`domain.early_risk`, FAO-56 `irrigation.compute`, `farm_brain.irrigation_view`, forecast, weather record, sensor / entered soil moisture, latest satellite result).
- Every statement is tagged: measured, satellite, SYNTHETIC DEMO, record, forecast, entered, model estimate, not available. Predictions are never shown as observations.
- Not enough data -> exactly: "Not enough information is available to make a reliable prediction. Please update your farm information or inspect your field." (status "Check your field").
- Yield is never given a number: the model is not calibrated on yield data. "Good" is never shown when model confidence is low.
- Delay irrigation is modelled by removing irrigation supply in the same early-risk model; Inspect is qualitative.
- The early-risk model was built for the establishment period; older crops get an explicit warning to also use satellite health and a field visit.
- Follow-up answers are rule-based from the saved result and labelled so; an LLM is used only if a provider is configured (`LLM_*`), with the saved facts only.

## Database (idempotent, in `database/schema.sql`)
`whatif_runs`, `whatif_recommendations`, `whatif_questions`, `whatif_feedback`, `whatif_prefs`. Language preference stays in `users.preferred_language`. Re-run `python backend/scripts/init_db.py` (Docker applies it on start).

## Voice, PDF, share
- Read aloud and the mic use the browser (Web Speech). Kannada is read only if the device has a Kannada voice; otherwise the page says so. Mic needs a browser with speech recognition; otherwise typing is used.
- PDF (English or Kannada) via fpdf2 + HarfBuzz with bundled Noto Sans fonts (SIL OFL). Dependencies added: `fpdf2`, `uharfbuzz`.
- Share uses the device share sheet, else copies text, else opens a WhatsApp link.

## Verified / not verified
Verified: 19 new backend tests (5 scenarios x bilingual content, missing data, compare, isolation, history, delete, follow-ups EN/KN, feedback, PDF EN/KN, prefs); full suite 308 passing; frontend type-check and build; headless-browser screenshots (desktop EN/KN, compare, mobile) in `docs/screenshots/`, using SYNTHETIC DEMO data.
Not verified: real voice playback and microphone capture (need a real browser/device), Kannada voice availability, Kannada wording by a native speaker, PDF rendering in every viewer, live weather/satellite (never run live here).
