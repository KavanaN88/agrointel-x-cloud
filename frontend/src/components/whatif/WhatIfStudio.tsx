import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, download } from "../../api";
import { useT } from "../../i18n";
import { Spinner } from "../common";
import { useSpeech } from "../assistant/useSpeech";
import { browserCanListen, useVoiceInput } from "../assistant/useVoiceInput";
import type { Bi, HistoryItem, Impact, Pt, Row, Status, WhatIfResult } from "./types";
import "./whatif.css";

const PRESETS = ["rain", "water", "both", "delay_irrigation", "inspect"] as const;
const ICON: Record<string, string> = { rain: "🌧", water: "💧", both: "🌧💧", delay_irrigation: "⏳", inspect: "🔍" };
const NAME: Record<string, Bi> = {
  rain: { en: "+30 mm rain", kn: "+30 ಮಿ.ಮೀ ಮಳೆ" }, water: { en: "Full irrigation", kn: "ಪೂರ್ಣ ನೀರಾವರಿ" }, both: { en: "Rain + full irrigation", kn: "ಮಳೆ + ಪೂರ್ಣ ನೀರಾವರಿ" },
  delay_irrigation: { en: "Delay irrigation", kn: "ನೀರಾವರಿ ಮುಂದೂಡಿ" }, inspect: { en: "Inspect the field", kn: "ಹೊಲ ಪರಿಶೀಲಿಸಿ" } };
const DESC: Record<string, Bi> = {
  rain: { en: "What if good rain arrives?", kn: "ಒಳ್ಳೆಯ ಮಳೆ ಬಂದರೆ?" }, water: { en: "What if I water fully?", kn: "ಪೂರ್ಣ ನೀರು ಕೊಟ್ಟರೆ?" }, both: { en: "Rain and watering together", kn: "ಮಳೆ ಮತ್ತು ನೀರು ಒಟ್ಟಿಗೆ" },
  delay_irrigation: { en: "What if I wait?", kn: "ಕಾಯಿದರೆ ಏನು?" }, inspect: { en: "Look at the field first", kn: "ಮೊದಲು ಹೊಲ ನೋಡಿ" } };
const UI = {
  title: { en: "What-if scenarios", kn: "ಏನಾದರೆ ಸನ್ನಿವೇಶಗಳು" }, sub: { en: "See in simple words what may happen to your crop, and what to do.", kn: "ನಿಮ್ಮ ಬೆಳೆಗೆ ಏನಾಗಬಹುದು ಮತ್ತು ಏನು ಮಾಡಬೇಕು ಎಂದು ಸರಳ ಮಾತಿನಲ್ಲಿ ನೋಡಿ." },
  A: { en: "Current field condition", kn: "ಈಗಿನ ಹೊಲದ ಸ್ಥಿತಿ" }, B: { en: "Selected scenario", kn: "ಆಯ್ಕೆ ಮಾಡಿದ ಸನ್ನಿವೇಶ" }, C: { en: "Expected changes (prediction)", kn: "ನಿರೀಕ್ಷಿತ ಬದಲಾವಣೆಗಳು (ಮುನ್ಸೂಚನೆ)" },
  D: { en: "Impact on your crop", kn: "ನಿಮ್ಮ ಬೆಳೆಯ ಮೇಲೆ ಪರಿಣಾಮ" }, E: { en: "What you can do", kn: "ನೀವು ಏನು ಮಾಡಬಹುದು" }, F: { en: "Important warning", kn: "ಮುಖ್ಯ ಎಚ್ಚರಿಕೆ" }, G: { en: "Why this recommendation", kn: "ಈ ಶಿಫಾರಸು ಏಕೆ" },
  tech: { en: "Technical details", kn: "ತಾಂತ್ರಿಕ ವಿವರಗಳು" }, compare: { en: "Compare all scenarios", kn: "ಎಲ್ಲ ಸನ್ನಿವೇಶ ಹೋಲಿಸಿ" }, history: { en: "Scenario history", kn: "ಸನ್ನಿವೇಶ ಇತಿಹಾಸ" },
  speak: { en: "Read aloud", kn: "ಓದಿ ಹೇಳಿ" }, stop: { en: "Stop", kn: "ನಿಲ್ಲಿಸಿ" }, pdf: { en: "Download PDF", kn: "PDF ಡೌನ್‌ಲೋಡ್" }, share: { en: "Share", kn: "ಹಂಚಿಕೊಳ್ಳಿ" }, copied: { en: "Copied to clipboard", kn: "ನಕಲಿಸಲಾಗಿದೆ" },
  ask: { en: "Ask AgriAgent about this", kn: "ಈ ಬಗ್ಗೆ AgriAgent ಅನ್ನು ಕೇಳಿ" }, askph: { en: "Type your question…", kn: "ನಿಮ್ಮ ಪ್ರಶ್ನೆ ಬರೆಯಿರಿ…" }, send: { en: "Ask", kn: "ಕೇಳಿ" },
  mic: { en: "Speak your question", kn: "ಪ್ರಶ್ನೆಯನ್ನು ಮಾತನಾಡಿ" }, nomic: { en: "Voice input is not available in this browser. Please type.", kn: "ಈ ಬ್ರೌಸರ್‌ನಲ್ಲಿ ಧ್ವನಿ ಇನ್‌ಪುಟ್ ಲಭ್ಯವಿಲ್ಲ. ದಯವಿಟ್ಟು ಟೈಪ್ ಮಾಡಿ." },
  novoice: { en: "This device has no voice for this language, so it cannot read aloud.", kn: "ಈ ಸಾಧನದಲ್ಲಿ ಈ ಭಾಷೆಯ ಧ್ವನಿ ಇಲ್ಲ, ಆದ್ದರಿಂದ ಓದಿ ಹೇಳಲು ಸಾಧ್ಯವಿಲ್ಲ." }, nospeech: { en: "Read-aloud is not supported in this browser.", kn: "ಈ ಬ್ರೌಸರ್‌ನಲ್ಲಿ ಓದಿ ಹೇಳುವ ಸೌಲಭ್ಯ ಇಲ್ಲ." },
  helpful: { en: "Was this helpful?", kn: "ಇದು ಸಹಾಯಕವಾಯಿತೇ?" }, yes: { en: "Yes", kn: "ಹೌದು" }, no: { en: "No", kn: "ಇಲ್ಲ" }, thanks: { en: "Thank you for your feedback.", kn: "ನಿಮ್ಮ ಅಭಿಪ್ರಾಯಕ್ಕೆ ಧನ್ಯವಾದ." },
  farm: { en: "Farm", kn: "ಜಮೀನು" }, conf: { en: "Confidence", kn: "ವಿಶ್ವಾಸ" }, run: { en: "Choose a scenario above to see what may happen.", kn: "ಏನಾಗಬಹುದು ಎಂದು ನೋಡಲು ಮೇಲಿನ ಸನ್ನಿವೇಶವನ್ನು ಆರಿಸಿ." },
  nohist: { en: "No scenarios saved yet.", kn: "ಇನ್ನೂ ಯಾವುದೇ ಸನ್ನಿವೇಶ ಉಳಿಸಿಲ್ಲ." }, open: { en: "Open", kn: "ತೆರೆಯಿರಿ" }, del: { en: "Delete", kn: "ಅಳಿಸಿ" }, loading: { en: "Working it out…", kn: "ಲೆಕ್ಕ ಹಾಕಲಾಗುತ್ತಿದೆ…" },
  missing: { en: "Information that would make this clearer:", kn: "ಇದನ್ನು ಇನ್ನಷ್ಟು ಸ್ಪಷ್ಟಗೊಳಿಸುವ ಮಾಹಿತಿ:" }, pred: { en: "Prediction", kn: "ಮುನ್ಸೂಚನೆ" }, obs: { en: "Recorded now", kn: "ಈಗ ದಾಖಲಾಗಿರುವುದು" },
  q1: { en: "Why is this happening?", kn: "ಇದು ಏಕೆ ಆಗುತ್ತಿದೆ?" }, q2: { en: "What should I do next?", kn: "ಮುಂದೆ ಏನು ಮಾಡಬೇಕು?" }, q3: { en: "Is irrigation necessary?", kn: "ನೀರಾವರಿ ಅಗತ್ಯವೇ?" }, q4: { en: "What if it does not rain?", kn: "ಮಳೆ ಬರದಿದ್ದರೆ ಏನು?" },
  ai: { en: "AI answer", kn: "AI ಉತ್ತರ" }, rule: { en: "Answer from your saved result (rule-based, not an AI model)", kn: "ನಿಮ್ಮ ಉಳಿಸಿದ ಫಲಿತಾಂಶದಿಂದ ಉತ್ತರ (ನಿಯಮ ಆಧಾರಿತ, AI ಮಾದರಿ ಅಲ್ಲ)" },
  trend: { better: { en: "Better", kn: "ಉತ್ತಮ" }, same: { en: "No big change", kn: "ದೊಡ್ಡ ಬದಲಾವಣೆ ಇಲ್ಲ" }, worse: { en: "Worse", kn: "ಹದಗೆಡಬಹುದು" }, unknown: { en: "Not known", kn: "ಗೊತ್ತಿಲ್ಲ" } } as Record<string, Record<string, Bi>> | Record<string, Bi>,
  kn_note: { en: "Kannada text is machine-written and should be checked by a Kannada speaker.", kn: "ಕನ್ನಡ ಪಠ್ಯವನ್ನು ಕನ್ನಡ ತಿಳಿದವರು ಪರಿಶೀಲಿಸಬೇಕು." },
} as const;
const TREND_ICON = { better: "↑", same: "→", worse: "↓", unknown: "?" } as const;
const EVT: Record<string, Bi> = { measured: { en: "measured", kn: "ಅಳತೆ" }, satellite: { en: "satellite", kn: "ಉಪಗ್ರಹ" }, synthetic: { en: "SYNTHETIC DEMO", kn: "ಡೆಮೊ ಕೃತಕ" }, observed: { en: "record", kn: "ದಾಖಲೆ" },
  forecast: { en: "forecast", kn: "ಮುನ್ಸೂಚನೆ" }, entered: { en: "entered by you", kn: "ನೀವು ನಮೂದಿಸಿದ್ದು" }, estimated: { en: "model estimate", kn: "ಮಾದರಿ ಅಂದಾಜು" }, none: { en: "not available", kn: "ಲಭ್ಯವಿಲ್ಲ" } };

type L = "en" | "kn";
const Chip = ({ t, lang }: { t: string; lang: L }) => <span className={`wi-chip wi-ev-${t}`}>{EVT[t]?.[lang] ?? t}</span>;
const Badge = ({ s, lang }: { s: Status; lang: L }) => <span className={`wi-badge wi-st-${s.key}`}><b aria-hidden="true">{s.icon}</b> {s.label[lang]}</span>;
const Pts = ({ pts, lang }: { pts: Pt[]; lang: L }) => <ul className="wi-list">{pts.map((p, i) => <li key={i}>{p.text[lang]} <Chip t={p.type} lang={lang} /></li>)}</ul>;

export default function WhatIfStudio({ farmId }: { farmId: string }) {
  const { lang, setLang } = useT(); const l = (lang === "kn" ? "kn" : "en") as L; const u = (k: keyof typeof UI) => (UI[k] as unknown as Bi)[l];
  const [res, setRes] = useState<WhatIfResult | null>(null); const [busy, setBusy] = useState(""); const [err, setErr] = useState("");
  const [hist, setHist] = useState<HistoryItem[]>([]); const [showTech, setShowTech] = useState(false);
  const [q, setQ] = useState(""); const [qa, setQa] = useState<{ q: string; a: string; source: string }[]>([]); const [fb, setFb] = useState(false); const [toast, setToast] = useState("");
  const speech = useSpeech(null); const resultRef = useRef<HTMLDivElement>(null);
  const engine = browserCanListen() ? "browser" : "none";
  const voice = useVoiceInput({ lang: l, engine, onText: (t) => setQ(t) });

  const loadHist = useCallback(() => api<{ items: HistoryItem[] }>(`/whatif/history?farm_id=${farmId}&limit=20`).then((r) => setHist(r.items)).catch(() => undefined), [farmId]);
  useEffect(() => { setRes(null); setQa([]); loadHist(); }, [farmId, loadHist]);
  useEffect(() => { api<{ language: L; show_technical: boolean }>("/whatif/prefs").then((p) => { setShowTech(p.show_technical); if (!localStorage.getItem("agri.lang") && p.language) setLang(p.language); }).catch(() => undefined); /* eslint-disable-next-line */ }, []);
  useEffect(() => () => speech.stop(), []); // eslint-disable-line

  const open = (r: WhatIfResult) => { setRes(r); setQa([]); setFb(false); speech.stop(); setTimeout(() => resultRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 50); };
  const run = async (preset: string) => { setBusy(preset); setErr(""); try { open(await api<WhatIfResult>("/whatif/analyze", { json: { farm_id: farmId, preset, lang: l } })); loadHist(); } catch (e) { setErr((e as Error).message); } finally { setBusy(""); } };
  const cmp = async () => { setBusy("compare"); setErr(""); try { open(await api<WhatIfResult>("/whatif/compare", { json: { farm_id: farmId, lang: l } })); loadHist(); } catch (e) { setErr((e as Error).message); } finally { setBusy(""); } };
  const openHist = async (id: string) => { try { open(await api<WhatIfResult>(`/whatif/runs/${id}`)); } catch (e) { setErr((e as Error).message); } };
  const delHist = async (id: string) => { await api(`/whatif/runs/${id}`, { method: "DELETE" }).catch(() => undefined); if (res?.run_id === id) setRes(null); loadHist(); };
  const switchLang = (x: L) => { setLang(x); speech.stop(); api("/whatif/prefs", { method: "PUT", json: { language: x } }).catch(() => undefined); };
  const toggleTech = (v: boolean) => { setShowTech(v); api("/whatif/prefs", { method: "PUT", json: { show_technical: v } }).catch(() => undefined); };
  const flash = (m: string) => { setToast(m); setTimeout(() => setToast(""), 3500); };

  const spoken = useMemo(() => {
    if (!res) return "";
    const s = res.sections; const parts: string[] = [res.status.label[l], res.headline[l]];
    if (res.reliable) { parts.push(...s.current.points.slice(0, 3).map((p) => p.text[l])); s.actions.slice(0, 3).forEach((a) => parts.push(a.title[l] + ". " + a.text[l])); parts.push(s.warning[0]?.[l] ?? ""); }
    return parts.filter(Boolean).join(". ");
  }, [res, l]);
  const say = (id: string, text: string) => {
    if (speech.now.id === id) { speech.stop(); return; }
    const r = speech.speak(id, text, l); if (r === "no_voice") flash(u("novoice")); if (r === "unsupported") flash(u("nospeech"));
  };
  const shareText = () => res ? `${res.farm.name} — ${(res.preset_name ?? NAME[res.preset] ?? { en: "", kn: "" })[l]}\n${res.status.label[l]}\n${res.headline[l]}\n${res.sections.actions.slice(0, 3).map((a) => "• " + a.title[l]).join("\n")}\n(${res.disclaimer[l]})` : "";
  const share = async () => {
    const text = shareText();
    try { if (navigator.share) { await navigator.share({ title: "AgriAgent", text }); return; } await navigator.clipboard.writeText(text); flash(u("copied")); }
    catch { window.open(`https://wa.me/?text=${encodeURIComponent(text)}`, "_blank", "noopener"); }
  };
  const ask = async (text: string) => {
    if (!res || !text.trim()) return; setQ("");
    try { const r = await api<{ answer: string; source: string }>(`/whatif/runs/${res.run_id}/ask`, { json: { question: text, lang: l } }); setQa((p) => [...p, { q: text, a: r.answer, source: r.source }]); }
    catch (e) { setQa((p) => [...p, { q: text, a: (e as Error).message, source: "error" }]); }
  };
  const sendFb = async (helpful: boolean) => { if (!res) return; await api(`/whatif/runs/${res.run_id}/feedback`, { json: { helpful } }).catch(() => undefined); setFb(true); };

  const speaker = (id: string, text: string) => <button type="button" className="btn ghost sm" onClick={() => say(id, text)} aria-pressed={speech.now.id === id}>{speech.now.id === id ? "⏹ " + u("stop") : "🔊 " + u("speak")}</button>;

  return (
    <div className="wi">
      <div className="wi-head">
        <p className="wi-sub">{u("sub")}</p>
        <div className="wi-lang" role="group" aria-label="Language">{(["en", "kn"] as L[]).map((x) => <button key={x} type="button" className={l === x ? "on" : ""} aria-pressed={l === x} onClick={() => switchLang(x)}>{x === "en" ? "English" : "ಕನ್ನಡ"}</button>)}</div>
      </div>
      {l === "kn" && <p className="small wi-sub">{u("kn_note")}</p>}

      <div className="wi-presets">
        {PRESETS.map((k) => <button key={k} type="button" className={`wi-preset ${res?.preset === k ? "on" : ""}`} disabled={!!busy} onClick={() => run(k)}>
          <span className="wi-pi" aria-hidden="true">{ICON[k]}</span><b>{NAME[k][l]}</b><small>{DESC[k][l]}</small>{busy === k && <Spinner />}</button>)}
        <button type="button" className={`wi-preset wi-cmpbtn ${res?.kind === "compare" ? "on" : ""}`} disabled={!!busy} onClick={cmp}><span className="wi-pi" aria-hidden="true">⚖</span><b>{u("compare")}</b>{busy === "compare" && <Spinner />}</button>
      </div>
      {err && <div className="note error" role="alert">{err}</div>}
      {toast && <div className="note" role="status">{toast}</div>}
      {!res && !busy && <p className="wi-empty wi-sub">{u("run")}</p>}

      {res && <div ref={resultRef} className="wi-result" lang={l}>
        <div className="wi-top">
          <div><span className="muted small">{u("farm")}: {res.farm.name} · {res.farm.crop_name[l]} · {res.farm.stage_name[l]}</span>
            <h3>{(res.preset_name ?? NAME[res.preset] ?? UI.compare)[l]}</h3></div>
          <div className="wi-statline"><Badge s={res.status} lang={l} /><span className="small muted">{u("conf")}: {res.confidence.label[l]}</span></div>
        </div>
        <div className={`wi-headline wi-st-${res.status.key}`}><p>{res.headline[l]}</p></div>
        <div className="actions wi-tools">
          {speaker("result", spoken)}
          <button type="button" className="btn ghost sm" onClick={() => download(`/whatif/runs/${res.run_id}/pdf?lang=${l}`, `whatif-${l}.pdf`).catch((e) => setErr((e as Error).message))}>📄 {u("pdf")}</button>
          <button type="button" className="btn ghost sm" onClick={share}>↗ {u("share")}</button>
        </div>

        {res.kind === "compare" && res.rows && <div className="wi-cmp">{res.rows.map((r: Row) => <div key={r.preset} className={`wi-cmprow ${r.kind}`}>
          <div className="wi-cmphead"><b>{r.name[l]}</b><span className="wi-chip">{r.kind === "prediction" ? u("pred") : u("obs")}</span></div>
          <Badge s={r.status} lang={l} />{r.direction && <p className="small"><b>{r.direction[l]}</b></p>}<p className="small">{r.text[l]}</p></div>)}</div>}

        <section className="wi-sec"><h4>A. {u("A")}</h4><p><b>{res.sections.current.summary[l]}</b></p><Pts pts={res.sections.current.points} lang={l} /></section>
        {res.kind === "scenario" && res.sections.selected && <section className="wi-sec"><h4>B. {u("B")}</h4><p>{res.sections.selected.text[l]}</p>{res.sections.selected.note && <p className="small muted">{res.sections.selected.note[l]}</p>}</section>}
        {res.kind === "scenario" && res.sections.expected && <section className="wi-sec"><h4>C. {u("C")}</h4>
          {res.expected_status && <p><span className="small muted">{u("pred")}: </span><Badge s={res.expected_status} lang={l} /></p>}
          <p><b>{res.sections.expected.summary[l]}</b></p><Pts pts={res.sections.expected.points} lang={l} /></section>}
        {res.kind === "scenario" && res.sections.impact && <section className="wi-sec"><h4>D. {u("D")}</h4><div className="wi-impact">{res.sections.impact.map((i: Impact) =>
          <div key={i.key} className={`wi-imp wi-tr-${i.trend}`}><div className="wi-imphead"><b>{i.title[l]}</b><span className="wi-trend"><span aria-hidden="true">{TREND_ICON[i.trend]}</span> {(UI.trend as Record<string, Bi>)[i.trend][l]}</span></div>
            <p className="small">{i.text[l]}</p><Chip t={i.type} lang={l} /></div>)}</div></section>}

        <section className="wi-sec"><h4>E. {u("E")}</h4><div className="wi-actions">{res.sections.actions.map((a) =>
          <div key={a.key} className="wi-act"><span className="wi-ai" aria-hidden="true">{a.icon}</span><div><b>{a.title[l]}</b><p className="small">{a.text[l]}</p></div>
            <button type="button" className="btn ghost sm" aria-label={u("speak")} onClick={() => say(a.key, a.title[l] + ". " + a.text[l])}>{speech.now.id === a.key ? "⏹" : "🔊"}</button></div>)}</div>
          {res.data_gap_labels.length > 0 && <p className="small muted">{u("missing")} {res.data_gap_labels.map((g) => g[l]).join(", ")}.</p>}</section>
        <section className="wi-sec wi-warn"><h4>⚠ F. {u("F")}</h4><ul className="wi-list">{res.sections.warning.map((w, i) => <li key={i}>{w[l]}</li>)}</ul></section>
        <section className="wi-sec"><h4>G. {u("G")}</h4><Pts pts={res.sections.why} lang={l} /></section>

        <details className="wi-tech" open={showTech} onToggle={(e) => { const o = (e.currentTarget as HTMLDetailsElement).open; if (o !== showTech) toggleTech(o); }}>
          <summary>{u("tech")}</summary><pre>{JSON.stringify(res.technical, null, 2)}</pre></details>

        <section className="wi-sec"><h4>💬 {u("ask")}</h4>
          <div className="wi-chips">{(["q1", "q2", "q3", "q4"] as const).map((k) => <button key={k} type="button" className="btn ghost sm" onClick={() => ask(u(k))}>{u(k)}</button>)}</div>
          <form className="wi-ask" onSubmit={(e) => { e.preventDefault(); ask(q); }}>
            <input value={voice.interim || q} onChange={(e) => setQ(e.target.value)} placeholder={u("askph")} maxLength={500} aria-label={u("ask")} />
            <button type="button" className="btn ghost sm" onClick={voice.active ? voice.stop : voice.start} disabled={engine === "none"} aria-label={u("mic")} title={engine === "none" ? u("nomic") : u("mic")}>{voice.active ? "⏹" : "🎤"}</button>
            <button className="btn primary sm" type="submit" disabled={!q.trim()}>{u("send")}</button>
          </form>
          {engine === "none" && <p className="small muted">{u("nomic")}</p>}
          {voice.error && <p className="small muted" role="status">{String(voice.error)}</p>}
          {qa.map((x, i) => <div key={i} className="wi-qa"><p><b>{x.q}</b></p><p>{x.a}</p><p className="small muted">{x.source === "ai" ? u("ai") : x.source === "rules" ? u("rule") : ""} {x.source !== "error" && <button type="button" className="btn ghost sm" onClick={() => say("qa" + i, x.a)}>{speech.now.id === "qa" + i ? "⏹" : "🔊"}</button>}</p></div>)}
        </section>
        <div className="wi-fb small">{fb ? u("thanks") : <>{u("helpful")} <button type="button" className="btn ghost sm" onClick={() => sendFb(true)}>👍 {u("yes")}</button> <button type="button" className="btn ghost sm" onClick={() => sendFb(false)}>👎 {u("no")}</button></>}</div>
        <p className="small muted">{res.disclaimer[l]}</p>
      </div>}

      <section className="wi-hist"><h4>{u("history")}</h4>
        {hist.length === 0 ? <p className="muted small">{u("nohist")}</p> : <div className="wi-histlist">{hist.map((h) => <div key={h.id} className="wi-histrow">
          <div><b>{(h.preset_name ?? (h.kind === "compare" ? UI.compare : NAME[h.preset]))?.[l]}</b><div className="small muted">{new Date(h.created_at).toLocaleString(l === "kn" ? "kn-IN" : "en-IN")} · {h.farm_name} · {h.crop_name?.[l]}</div>
            <div className="small">{h.headline?.[l]}</div>{h.recommendations[0] && <div className="small muted">→ {h.recommendations[0].title[l]}</div>}</div>
          <div className="wi-histact"><Badge s={h.status} lang={l} /><button type="button" className="btn ghost sm" onClick={() => openHist(h.id)}>{u("open")}</button><button type="button" className="btn ghost sm" onClick={() => delHist(h.id)}>{u("del")}</button></div></div>)}</div>}
      </section>
    </div>
  );
}
