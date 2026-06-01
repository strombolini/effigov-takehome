"use client";

import Link from "next/link";
import { useEffect, useMemo, useReducer } from "react";
import { api, Case, statusBadgeClass, statusLabel } from "@/lib/api";
import { useLiveStream } from "@/lib/useLiveStream";
import { LivePill } from "@/components/LivePill";
import dynamic from "next/dynamic";
const CaseMap = dynamic(() => import("@/components/CaseMap"), { ssr: false });

type State = { cases: Case[]; loaded: boolean };
type Action = { type: "load"; cases: Case[] } | { type: "upsert"; c: Case };

function reducer(s: State, a: Action): State {
  switch (a.type) {
    case "load":   return { cases: a.cases, loaded: true };
    case "upsert": {
      const idx = s.cases.findIndex((x) => x.id === a.c.id);
      const next = [...s.cases];
      if (idx === -1) next.unshift(a.c);
      else next[idx] = a.c;
      return { ...s, cases: next };
    }
  }
}

const COLUMNS: { status: Case["status"]; title: string; sub: string }[] = [
  { status: "new",         title: "New",         sub: "Just opened, unassigned" },
  { status: "in_progress", title: "In progress", sub: "Being handled by staff" },
  { status: "escalated",   title: "Escalated",   sub: "Needs supervisor review" },
  { status: "resolved",    title: "Resolved",    sub: "Closed in the last 24h" },
];

function fmt(ts: string) { try { return new Date(ts).toLocaleString(); } catch { return ts; } }

export default function TriagePage() {
  const [state, dispatch] = useReducer(reducer, { cases: [], loaded: false });

  useEffect(() => {
    Promise.all([api.listCases(), api.liveCalls().catch(() => [] as number[])]).then(([cs, live]) => {
      const s = new Set(live);
      dispatch({ type: "load", cases: cs.map((c) => ({ ...c, is_live: s.has(c.id) })) });
    });
  }, []);
  useLiveStream((e) => {
    if (
      e.type === "case.created" ||
      e.type === "case.updated" ||
      e.type === "status.changed" ||
      e.type === "call.live" ||
      e.type === "call.ended"
    ) {
      dispatch({ type: "upsert", c: (e as any).case as Case });
    }
  });

  const byStatus = useMemo(() => {
    const out: Record<string, Case[]> = { new: [], in_progress: [], escalated: [], resolved: [] };
    for (const c of state.cases) (out[c.status] ||= []).push(c);
    return out;
  }, [state.cases]);

  return (
    <div className="space-y-6">
      <div>
        <div className="text-sm text-[color:var(--muted)]">Operations</div>
        <h1 className="text-3xl font-bold tracking-tight text-white">Triage Board</h1>
        <div className="text-sm text-[color:var(--muted)] mt-1">Cases grouped by status. Click any card to open it.</div>
      </div>

      <CaseMap cases={state.cases} />

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
        {COLUMNS.map((col) => {
          const items = byStatus[col.status] || [];
          return (
            <section key={col.status} className="panel p-4 flex flex-col min-h-[420px]">
              <div className="flex items-end justify-between mb-3">
                <div>
                  <h2 className="text-white font-semibold">{col.title}</h2>
                  <div className="text-[11px] text-[color:var(--muted)]">{col.sub}</div>
                </div>
                <div className="text-xs text-[color:var(--muted)] tabular-nums">{items.length}</div>
              </div>
              <div className="flex-1 space-y-2 overflow-y-auto scroll-thin pr-1">
                {items.length === 0 && (
                  <div className="text-xs text-[color:var(--muted)] py-6 text-center">No cases</div>
                )}
                {items.map((c) => (
                  <Link
                    href={`/cases/${c.id}`}
                    key={c.id}
                    className="block bg-white/[0.03] hover:bg-white/[0.06] border border-[color:var(--border)] rounded-lg p-3 transition"
                  >
                    <div className="flex items-center justify-between gap-2 mb-1">
                      <div className="text-sm text-white truncate flex items-center gap-2">
                        {c.caller_name || "Unknown caller"}
                        {c.is_live && <LivePill size="xs" />}
                      </div>
                      <span className={statusBadgeClass(c.status)}>{statusLabel(c.status)}</span>
                    </div>
                    <div className="text-xs text-[color:var(--muted)] truncate">{c.issue_type || "—"} · {c.department || "Unassigned"}</div>
                    <div className="text-[10px] text-[color:var(--muted)] mt-1">{fmt(c.created_at)}</div>
                  </Link>
                ))}
              </div>
            </section>
          );
        })}
      </div>
    </div>
  );
}
