"use client";

import Link from "next/link";
import { useEffect, useMemo, useReducer, useState } from "react";
import { Plus } from "lucide-react";
import { api, BACKEND_URL, Case, statusBadgeClass, statusLabel } from "@/lib/api";
import { useLiveStream } from "@/lib/useLiveStream";
import { LivePill } from "@/components/LivePill";

type State = { cases: Case[]; loaded: boolean };
type Action =
  | { type: "load"; cases: Case[] }
  | { type: "upsert"; c: Case };

function reducer(s: State, a: Action): State {
  switch (a.type) {
    case "load":
      return { cases: a.cases, loaded: true };
    case "upsert": {
      const idx = s.cases.findIndex((x) => x.id === a.c.id);
      const next = [...s.cases];
      if (idx === -1) next.unshift(a.c);
      else next[idx] = a.c;
      return { ...s, cases: next };
    }
  }
}

function fmt(ts: string) {
  try { return new Date(ts).toLocaleString(); } catch { return ts; }
}

export default function CasesPage() {
  const [state, dispatch] = useReducer(reducer, { cases: [], loaded: false });
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<string>("");
  const [showCreate, setShowCreate] = useState(false);

  useEffect(() => {
    Promise.all([
      api.listCases(q || undefined, status || undefined),
      api.liveCalls().catch(() => [] as number[]),
    ]).then(([cs, live]) => {
      const live_set = new Set(live);
      dispatch({
        type: "load",
        cases: cs.map((c) => ({ ...c, is_live: live_set.has(c.id) })),
      });
    });
  }, [q, status]);

  useLiveStream((e) => {
    if (
      e.type === "case.created" ||
      e.type === "case.updated" ||
      e.type === "status.changed" ||
      e.type === "call.live" ||
      e.type === "call.ended"
    ) {
      const c = (e as any).case as Case | undefined;
      if (!c) return;
      if (status && c.status !== status) return;
      if (q && !`${c.caller_name} ${c.issue_type} ${c.phone} ${c.address} ${c.description}`.toLowerCase().includes(q.toLowerCase())) return;
      dispatch({ type: "upsert", c });
    }
  });

  const empty = state.loaded && state.cases.length === 0;

  return (
    <div className="space-y-6">
      <div className="flex items-end justify-between">
        <div>
          <div className="text-sm text-[color:var(--muted)]">Operations</div>
          <h1 className="text-3xl font-bold tracking-tight text-white">Cases</h1>
        </div>
        <div className="flex gap-2">
          <button
            onClick={() => setShowCreate(true)}
            className="px-4 py-2 rounded-lg bg-white/5 hover:bg-white/10 text-sm text-white border border-[color:var(--border)] inline-flex items-center gap-2"
          >
            <Plus className="h-4 w-4" /> New case
          </button>
          <Link href="/call" className="px-4 py-2 rounded-lg bg-[color:var(--accent)] hover:bg-[color:var(--accent-strong)] text-sm font-medium text-white">Start Call</Link>
        </div>
      </div>

      <div className="panel p-4 flex flex-col md:flex-row gap-3">
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search name, phone, issue, address..."
          className="flex-1 bg-transparent border border-[color:var(--border)] rounded-lg px-3 py-2 text-sm outline-none focus:border-[color:var(--accent)]"
        />
        <select
          value={status}
          onChange={(e) => setStatus(e.target.value)}
          className="bg-[color:var(--panel)] border border-[color:var(--border)] rounded-lg px-3 py-2 text-sm text-white outline-none"
        >
          <option value="">All statuses</option>
          <option value="new">New</option>
          <option value="in_progress">In progress</option>
          <option value="resolved">Resolved</option>
          <option value="escalated">Escalated</option>
        </select>
      </div>

      <div className="panel overflow-hidden">
        <table className="w-full text-sm">
          <thead className="bg-white/[0.03] text-left text-[color:var(--muted)]">
            <tr>
              <th className="px-4 py-3 font-medium">#</th>
              <th className="px-4 py-3 font-medium">Caller</th>
              <th className="px-4 py-3 font-medium">Issue</th>
              <th className="px-4 py-3 font-medium">Department</th>
              <th className="px-4 py-3 font-medium">Status</th>
              <th className="px-4 py-3 font-medium">Created</th>
            </tr>
          </thead>
          <tbody>
            {state.cases.map((c) => (
              <tr key={c.id} className="border-t border-[color:var(--border)] hover:bg-white/[0.02]">
                <td className="px-4 py-3 text-[color:var(--muted)]">#{c.id}</td>
                <td className="px-4 py-3">
                  <div className="flex items-center gap-2">
                    <Link href={`/cases/${c.id}`} className="text-white hover:text-[color:var(--accent)]">{c.caller_name || "Unknown"}</Link>
                    {c.is_live && <LivePill size="xs" />}
                  </div>
                  <div className="text-xs text-[color:var(--muted)]">{c.phone || ""}</div>
                </td>
                <td className="px-4 py-3">
                  <div className="text-white">{c.issue_type || "—"}</div>
                  <div className="text-xs text-[color:var(--muted)] truncate max-w-[28ch]">{c.address || ""}</div>
                </td>
                <td className="px-4 py-3 text-[color:var(--muted)]">{c.department || "—"}</td>
                <td className="px-4 py-3"><span className={statusBadgeClass(c.status)}>{statusLabel(c.status)}</span></td>
                <td className="px-4 py-3 text-[color:var(--muted)]">{fmt(c.created_at)}</td>
              </tr>
            ))}
            {empty && (
              <tr><td colSpan={6} className="px-4 py-10 text-center text-[color:var(--muted)]">No cases yet. <Link className="text-[color:var(--accent)]" href="/call">Start a call →</Link></td></tr>
            )}
          </tbody>
        </table>
      </div>

      {showCreate && (
        <CreateCaseModal
          onClose={() => setShowCreate(false)}
          onCreated={(c) => {
            dispatch({ type: "upsert", c });
            setShowCreate(false);
          }}
        />
      )}
    </div>
  );
}

const DEPARTMENTS = ["Public Works", "Animal Control", "Code Enforcement", "Utilities", "Police (Non-Emergency)", "311"];

function CreateCaseModal({
  onClose,
  onCreated,
}: {
  onClose: () => void;
  onCreated: (c: Case) => void;
}) {
  const [caller_name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [issue_type, setIssue] = useState("");
  const [address, setAddress] = useState("");
  const [description, setDescription] = useState("");
  const [department, setDepartment] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function submit() {
    setErr(null);
    setSubmitting(true);
    try {
      // The backend accepts an empty body; every field is optional. Only send
      // what staff actually filled in so the case shows up exactly as typed.
      const payload: Record<string, string> = {};
      if (caller_name.trim()) payload.caller_name = caller_name.trim();
      if (phone.trim())       payload.phone = phone.trim();
      if (issue_type.trim())  payload.issue_type = issue_type.trim();
      if (address.trim())     payload.address = address.trim();
      if (description.trim()) payload.description = description.trim();
      if (department)         payload.department = department;

      const r = await fetch(`${BACKEND_URL}/cases`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
      const c = (await r.json()) as Case;
      onCreated(c);
    } catch (e: any) {
      setErr(e?.message || String(e));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center pt-24 bg-black/60 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="panel w-full max-w-xl mx-4 p-6 space-y-5"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-4">
          <div>
            <div className="text-sm text-[color:var(--muted)]">Operations</div>
            <h2 className="text-xl font-bold tracking-tight text-white">New case</h2>
            <div className="text-xs text-[color:var(--muted)] mt-1">
              Any field can be left blank. Staff often log a case with whatever the resident gave them and fill the rest later.
            </div>
          </div>
          <button onClick={onClose} className="text-[color:var(--muted)] hover:text-white text-sm">Close</button>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <Field label="Caller name">
            <input value={caller_name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Daniel Lurie" className={inputCls} />
          </Field>
          <Field label="Phone">
            <input value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="(415) 555-0199" className={inputCls} />
          </Field>
          <Field label="Issue type">
            <input value={issue_type} onChange={(e) => setIssue(e.target.value)} placeholder="pothole, missed trash, ..." className={inputCls} />
          </Field>
          <Field label="Department">
            <select value={department} onChange={(e) => setDepartment(e.target.value)} className={inputCls}>
              <option value="">— Auto / unassigned —</option>
              {DEPARTMENTS.map((d) => <option key={d} value={d}>{d}</option>)}
            </select>
          </Field>
          <Field label="Address" className="col-span-2">
            <input value={address} onChange={(e) => setAddress(e.target.value)} placeholder="680 Indiana Street" className={inputCls} />
          </Field>
          <Field label="Description" className="col-span-2">
            <textarea value={description} onChange={(e) => setDescription(e.target.value)} rows={3} placeholder="One-sentence description (optional)" className={inputCls} />
          </Field>
        </div>

        {err && <div className="text-sm text-[color:var(--bad)]">{err}</div>}

        <div className="flex items-center justify-end gap-2 pt-1">
          <button onClick={onClose} className="px-4 py-2 rounded-lg text-sm text-[color:var(--muted)] hover:text-white">Cancel</button>
          <button
            onClick={submit}
            disabled={submitting}
            className="px-4 py-2 rounded-lg bg-[color:var(--accent-strong)] hover:bg-[color:var(--accent)] disabled:opacity-60 text-sm font-medium text-white"
          >
            {submitting ? "Creating…" : "Create case"}
          </button>
        </div>
      </div>
    </div>
  );
}

const inputCls = "w-full bg-[color:var(--panel)] border border-[color:var(--border)] rounded-lg px-3 py-2 text-sm text-white outline-none focus:border-[color:var(--accent)]";

function Field({ label, className = "", children }: { label: string; className?: string; children: React.ReactNode }) {
  return (
    <div className={className}>
      <div className="text-[11px] uppercase tracking-wider text-[color:var(--muted)] mb-1.5">{label}</div>
      {children}
    </div>
  );
}
