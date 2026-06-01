"use client";

import { useEffect, useReducer, useRef, useState } from "react";
import Link from "next/link";
import {
  api,
  CaseDetail,
  CaseEvent,
  CaseStatus,
  statusBadgeClass,
  statusLabel,
  TranscriptEntry,
} from "@/lib/api";
import { useLiveStream } from "@/lib/useLiveStream";
import { LivePill } from "@/components/LivePill";

type State = { case: CaseDetail | null };
type Action =
  | { type: "load"; c: CaseDetail }
  | { type: "patch"; c: Partial<CaseDetail> & { id: number } }
  | { type: "transcript"; entry: TranscriptEntry };

function reducer(s: State, a: Action): State {
  if (!s.case && a.type !== "load") return s;
  switch (a.type) {
    case "load":
      return { case: a.c };
    case "patch":
      if (!s.case || a.c.id !== s.case.id) return s;
      return { case: { ...s.case, ...a.c } as CaseDetail };
    case "transcript": {
      if (!s.case) return s;
      if (s.case.transcript.some((t) => t.id === a.entry.id)) return s;
      return { case: { ...s.case, transcript: [...s.case.transcript, a.entry] } };
    }
  }
}

function fmtTime(ts: string) {
  try { return new Date(ts).toLocaleTimeString(); } catch { return ts; }
}

const STATUSES: CaseStatus[] = ["new", "in_progress", "resolved", "escalated"];

export default function CaseDetailPage() {
  const [id, setId] = useState<string>("");
  const [state, dispatch] = useReducer(reducer, { case: null });
  const [error, setError] = useState<string | null>(null);
  const transcriptRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const m = typeof window !== "undefined" ? window.location.pathname.match(/\/cases\/(\d+)/) : null;
    const parsed = m ? m[1] : "";
    setId(parsed);
    if (!parsed) return;
    api.getCase(parsed)
      .then((c) => dispatch({ type: "load", c }))
      .catch((e) => setError(String(e)));
  }, []);

  useLiveStream((e) => {
    if (!state.case) return;
    const cid = state.case.id;
    if (
      e.type === "case.updated" ||
      e.type === "status.changed" ||
      e.type === "case.created" ||
      e.type === "call.live" ||
      e.type === "call.ended" ||
      e.type === "supervisor.flag"
    ) {
      const c = (e as any).case as CaseDetail;
      if (c && c.id === cid) dispatch({ type: "patch", c });
    } else if (e.type === "transcript.appended" && e.case_id === cid) {
      dispatch({ type: "transcript", entry: e.entry });
    }
  });

  // Auto-scroll transcript.
  useEffect(() => {
    transcriptRef.current?.scrollTo({ top: transcriptRef.current.scrollHeight, behavior: "smooth" });
  }, [state.case?.transcript.length]);

  if (error) {
    return <div className="text-[color:var(--bad)]">Error loading case #{id}: {error}</div>;
  }
  if (!state.case) {
    return <div className="text-[color:var(--muted)]">Loading case #{id}…</div>;
  }
  const c = state.case;

  async function setStatus(s: CaseStatus) {
    const updated = await api.patchCase(c.id, { status: s });
    dispatch({ type: "patch", c: updated as any });
  }

  return (
    <div className="space-y-6">
      <div className="flex items-end justify-between">
        <div>
          <Link href="/" className="text-sm text-[color:var(--muted)] hover:text-white">← Cases</Link>
          <div className="mt-1 flex items-center gap-3">
            <h1 className="text-2xl font-bold tracking-tight text-white">Case #{c.id}</h1>
            <span className={statusBadgeClass(c.status)}>{statusLabel(c.status)}</span>
            {c.is_live && <LivePill size="sm" />}
          </div>
          <div className="text-sm text-[color:var(--muted)] mt-1">{c.issue_type || "—"} • {c.department || "—"}</div>
        </div>
        <div className="flex gap-2">
          {STATUSES.map((s) => (
            <button
              key={s}
              onClick={() => setStatus(s)}
              className={`px-3 py-1.5 rounded-lg text-xs border ${c.status === s ? "bg-[color:var(--accent)] text-white border-[color:var(--accent)]" : "border-[color:var(--border)] text-[color:var(--muted)] hover:text-white hover:bg-white/5"}`}
            >
              {statusLabel(s)}
            </button>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-5 gap-6">
        {/* Transcript */}
        <section className="panel p-5 lg:col-span-3 flex flex-col min-h-[520px]">
          <h2 className="text-sm font-semibold text-white mb-3 tracking-wide">Transcript</h2>
          <div ref={transcriptRef} className="scroll-thin flex-1 overflow-y-auto pr-2 space-y-3">
            {c.transcript.length === 0 && (
              <div className="text-sm text-[color:var(--muted)]">Waiting for caller…</div>
            )}
            {c.transcript.map((t) => (
              <div
                key={t.id}
                className={`max-w-[80%] ${t.role === "agent" ? "ml-auto text-right" : ""}`}
              >
                <div className={`text-xs mb-1 ${t.role === "agent" ? "text-[color:var(--accent)]" : "text-[color:var(--muted)]"}`}>
                  {t.role === "agent" ? "Effie" : t.role === "caller" ? "Resident" : "System"}
                  <span className="text-[10px] text-[color:var(--muted)] ml-2">{fmtTime(t.ts)}</span>
                </div>
                <div className={`inline-block rounded-2xl px-4 py-2 text-sm leading-relaxed ${t.role === "agent" ? "bg-[color:var(--accent)]/20 border border-[color:var(--accent)]/40 text-white" : "bg-white/[0.04] border border-[color:var(--border)] text-white"}`}>
                  {t.text}
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* Right column */}
        <div className="lg:col-span-2 space-y-6">
          <section className="panel p-5">
            <h2 className="text-sm font-semibold text-white mb-3 tracking-wide">Incident Location</h2>
            <div className="bg-white/[0.04] border border-[color:var(--border)] rounded-lg px-3 py-2 text-sm text-white mb-3">{c.address || "—"}</div>
            <div className="rounded-lg overflow-hidden border border-[color:var(--border)] aspect-[5/3]">
              {c.address ? (
                <iframe
                  title="map"
                  className="w-full h-full"
                  loading="lazy"
                  src={`https://www.openstreetmap.org/export/embed.html?bbox=-122.42,37.76,-122.38,37.79&layer=mapnik&marker=37.775,-122.405`}
                />
              ) : (
                <div className="w-full h-full flex items-center justify-center text-[color:var(--muted)] text-xs">No address provided</div>
              )}
            </div>
          </section>

          <section className="panel p-5">
            <h2 className="text-sm font-semibold text-white mb-3 tracking-wide">Caller Info</h2>
            <div className="grid grid-cols-2 gap-3 text-sm">
              <Field label="Caller Name" value={c.caller_name} />
              <Field label="Callback Number" value={c.callback_number || c.phone} />
              <Field label="Caller Location" value={c.caller_location} />
              <Field label="Phone Number" value={c.phone} />
            </div>
          </section>

          <section className="panel p-5">
            <h2 className="text-sm font-semibold text-white mb-3 tracking-wide">Call Summary</h2>
            <div className="text-sm text-white leading-relaxed">
              {c.summary || <span className="text-[color:var(--muted)]">Summary is generated at the end of the call.</span>}
            </div>
          </section>

          <section className="panel p-5">
            <h2 className="text-sm font-semibold text-white mb-3 tracking-wide">Audit Log</h2>
            <ul className="space-y-2 max-h-72 overflow-y-auto scroll-thin pr-2">
              {c.events.length === 0 && (
                <li className="text-sm text-[color:var(--muted)]">No activity yet.</li>
              )}
              {[...c.events].reverse().map((e) => (
                <AuditRow key={e.id} e={e} />
              ))}
            </ul>
          </section>
        </div>
      </div>
    </div>
  );
}

function AuditRow({ e }: { e: CaseEvent }) {
  const ts = (() => { try { return new Date(e.ts).toLocaleString(); } catch { return e.ts; } })();
  let title = "";
  let detail: string | null = null;
  let tone: "neutral" | "warn" = "neutral";
  switch (e.kind) {
    case "created":         title = "Case created"; break;
    case "status_changed":  title = `Status: ${e.old_value || "—"} → ${e.new_value}`; break;
    case "field_changed":   title = `${e.field} updated`; detail = `${e.old_value ?? "—"} → ${e.new_value ?? "—"}`; break;
    case "note_added":      title = "Note added"; detail = e.new_value || null; break;
    case "summary_set":     title = "Summary generated"; break;
    case "supervisor_flag": title = "Supervisor flag"; detail = e.new_value || null; tone = "warn"; break;
    default:                title = e.kind;
  }
  return (
    <li className="text-sm">
      <div className="flex items-baseline gap-2">
        <span className={`inline-block h-1.5 w-1.5 rounded-full ${tone === "warn" ? "bg-[color:var(--bad)]" : "bg-[color:var(--accent)]"}`} />
        <span className="text-white">{title}</span>
        <span className="ml-auto text-[10px] text-[color:var(--muted)]">{ts}</span>
      </div>
      {detail && <div className="text-xs text-[color:var(--muted)] ml-3.5 truncate">{detail}</div>}
    </li>
  );
}

function Field({ label, value }: { label: string; value: string | null | undefined }) {
  return (
    <div>
      <div className="text-[10px] uppercase tracking-wider text-[color:var(--muted)] mb-1">{label}</div>
      <div className="bg-white/[0.04] border border-[color:var(--border)] rounded-lg px-3 py-2 text-sm text-white min-h-[36px]">{value || "—"}</div>
    </div>
  );
}
