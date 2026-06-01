// Tiny typed client for the EffiGov backend.

export const BACKEND_URL =
  process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";
export const BACKEND_WS =
  process.env.NEXT_PUBLIC_BACKEND_WS || "ws://localhost:8000/ws";

export type CaseStatus = "new" | "in_progress" | "resolved" | "escalated";

export type Case = {
  id: number;
  caller_name: string | null;
  phone: string | null;
  callback_number: string | null;
  address: string | null;
  caller_location: string | null;
  issue_type: string | null;
  description: string | null;
  department: string | null;
  status: CaseStatus;
  notes: string | null;
  summary: string | null;
  resolved_at: string | null;
  escalated: boolean;
  is_live: boolean;
  lat: number | null;
  lng: number | null;
  created_at: string;
  updated_at: string;
};

export type TranscriptEntry = {
  id: number;
  role: "caller" | "agent" | "system";
  text: string;
  ts: string;
};

export type CaseEvent = {
  id: number;
  kind: string;
  field: string | null;
  old_value: string | null;
  new_value: string | null;
  ts: string;
};

export type CaseDetail = Case & {
  transcript: TranscriptEntry[];
  events: CaseEvent[];
};

export type Overview = {
  total_calls: number;
  resolved_independently_pct: number;
  escalated_pct: number;
  median_resolution_minutes: number;
  top_departments: { department: string; count: number }[];
  call_volume: { date: string; count: number }[];
  case_types: { type: string; count: number }[];
};

async function j<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${BACKEND_URL}${path}`, {
    cache: "no-store",
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!r.ok) throw new Error(`${r.status} ${path}`);
  return r.json();
}

export const api = {
  listCases: (q?: string, status?: string) => {
    const qs = new URLSearchParams();
    if (q) qs.set("q", q);
    if (status) qs.set("status", status);
    const s = qs.toString();
    return j<Case[]>(`/cases${s ? `?${s}` : ""}`);
  },
  getCase: (id: number | string) => j<CaseDetail>(`/cases/${id}`),
  patchCase: (id: number | string, patch: Partial<Case>) =>
    j<Case>(`/cases/${id}`, { method: "PATCH", body: JSON.stringify(patch) }),
  overview: () => j<Overview>("/overview"),
  liveCalls: () => j<number[]>("/live_calls"),
  token: (identity?: string, room?: string) =>
    j<{ token: string; url: string; room: string; identity: string }>("/token", {
      method: "POST",
      body: JSON.stringify({ identity, room }),
    }),
};

export function statusBadgeClass(s: CaseStatus): string {
  switch (s) {
    case "new":         return "badge badge-new";
    case "in_progress": return "badge badge-progress";
    case "resolved":    return "badge badge-resolved";
    case "escalated":   return "badge badge-escalated";
    default:            return "badge";
  }
}

export function statusLabel(s: CaseStatus): string {
  return s === "in_progress" ? "In progress" : s.charAt(0).toUpperCase() + s.slice(1);
}
