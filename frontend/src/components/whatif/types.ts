export type Bi = { en: string; kn: string };
export type EvType = "measured" | "satellite" | "synthetic" | "observed" | "forecast" | "entered" | "estimated" | "none";
export interface Pt { text: Bi; type: EvType }
export interface Status { key: "good" | "attention" | "high_risk" | "check_field"; label: Bi; icon: string }
export interface Impact { key: string; title: Bi; text: Bi; trend: "better" | "same" | "worse" | "unknown"; type: EvType }
export interface Action { key: string; icon: string; title: Bi; text: Bi }
export interface Row { preset: string; name: Bi; kind: "observed" | "prediction"; status: Status; direction: ({ key: string } & Bi) | null; text: Bi }
export interface WhatIfResult {
  run_id: string; kind: "scenario" | "compare"; preset: string; preset_name?: Bi; created_at: string; reliable: boolean; farm: { id: string; name: string; crop_name: Bi; stage_name: Bi };
  status: Status; expected_status?: Status | null; headline: Bi; confidence: { level: string; label: Bi };
  sections: { current: { summary: Bi; points: Pt[] }; selected?: { text: Bi; note: Bi | null }; expected?: { summary: Bi; points: Pt[] }; impact?: Impact[]; actions: Action[]; warning: Bi[]; why: Pt[] };
  rows?: Row[]; data_gap_labels: Bi[]; evidence_labels: Record<EvType, Bi>; technical: Record<string, unknown>; disclaimer: Bi;
}
export interface HistoryItem { id: string; farm_name: string; kind: string; preset: string; created_at: string; status: Status; headline: Bi; preset_name: Bi | null; crop_name: Bi; recommendations: { action_key: string; title: Bi; detail: Bi }[] }
