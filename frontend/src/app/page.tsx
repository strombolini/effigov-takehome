"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { FileText } from "lucide-react";
import { api, Overview } from "@/lib/api";
import { useLiveStream } from "@/lib/useLiveStream";

function fmtDate(d: Date) {
  return d.toISOString().slice(0, 10);
}

const PIE_COLORS = ["#5da8ff", "#a78bfa", "#f472b6", "#34d399", "#fbbf24", "#fb923c", "#60a5fa", "#94a3b8"];

export default function OverviewHome() {
  const [data, setData] = useState<Overview | null>(null);
  const [start] = useState(() => fmtDate(new Date(Date.now() - 7 * 86400_000)));
  const [end] = useState(() => fmtDate(new Date()));

  // Debounced KPI refresh: transcript.appended events fire many times per call,
  // and KPIs aren't affected by them. Refresh only on events that can move
  // a KPI, and at most once per 1.5s.
  const pendingRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  async function refreshNow() { setData(await api.overview()); }
  function refresh() {
    if (pendingRef.current) return;
    pendingRef.current = setTimeout(() => {
      pendingRef.current = null;
      refreshNow();
    }, 1500);
  }
  useEffect(() => {
    refreshNow();
    return () => { if (pendingRef.current) clearTimeout(pendingRef.current); };
  }, []);
  useLiveStream((e) => {
    if (
      e.type === "case.created" ||
      e.type === "case.updated" ||
      e.type === "status.changed" ||
      e.type === "call.live" ||
      e.type === "call.ended"
    ) refresh();
  });

  const kpis = data ?? {
    total_calls: 0, resolved_independently_pct: 0, escalated_pct: 0,
    median_resolution_minutes: 0, top_departments: [], call_volume: [], case_types: [],
  };

  return (
    <div className="space-y-6">
      <div className="flex items-end justify-between">
        <h1 className="text-3xl font-bold tracking-tight text-white">Overview</h1>
        <div className="flex gap-2 items-center">
          <select className="bg-[color:var(--panel)] border border-[color:var(--border)] rounded-lg px-3 py-2 text-sm text-white">
            <option>This Month</option>
            <option>This Week</option>
            <option>This Quarter</option>
          </select>
          <input value={start} readOnly className="bg-[color:var(--panel)] border border-[color:var(--border)] rounded-lg px-3 py-2 text-sm text-white w-32 text-center" />
          <span className="text-[color:var(--muted)]">-</span>
          <input value={end} readOnly className="bg-[color:var(--panel)] border border-[color:var(--border)] rounded-lg px-3 py-2 text-sm text-white w-32 text-center" />
          <button className="px-4 py-2 rounded-lg bg-[color:var(--accent-strong)] hover:bg-[color:var(--accent)] text-sm font-medium text-white inline-flex items-center gap-2"><FileText className="h-4 w-4" /> Generate Report</button>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        <Kpi value={`${kpis.resolved_independently_pct}%`} label="of admin calls handled independently" />
        <Kpi value={`${kpis.escalated_pct}%`} label="of calls escalated to emergency" trend="down" />
        <Kpi value={`${kpis.total_calls.toLocaleString()}`} label="Total Calls Handled" />
        <Kpi value={`${kpis.median_resolution_minutes}`} suffix="minutes" label="Median Resolution Time" />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <section className="panel p-5">
          <h3 className="text-base font-semibold text-white mb-1">Top Routed Departments</h3>
          <div className="text-xs text-[color:var(--muted)] mb-3">This Month</div>
          <div className="h-[260px]">
            <ResponsiveContainer>
              <BarChart data={kpis.top_departments} layout="vertical" margin={{ left: 30, right: 30, top: 10, bottom: 10 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1b2748" horizontal={false} />
                <XAxis type="number" stroke="#8a98c0" tick={{ fontSize: 11 }} />
                <YAxis dataKey="department" type="category" stroke="#cdd6f4" width={150} tick={{ fontSize: 12 }} />
                <Tooltip contentStyle={{ background: "#0b1429", border: "1px solid #1b2748", color: "#fff" }} />
                <Legend verticalAlign="top" align="right" iconType="square" wrapperStyle={{ paddingBottom: 8 }} />
                <Bar dataKey="count" fill="#5da8ff" radius={[0, 6, 6, 0]} name="Calls Routed" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="panel p-5">
          <h3 className="text-base font-semibold text-white mb-1">Call Volume</h3>
          <div className="text-xs text-[color:var(--muted)] mb-3">This Month</div>
          <div className="h-[260px]">
            <ResponsiveContainer>
              <LineChart data={kpis.call_volume} margin={{ left: 10, right: 20, top: 10, bottom: 10 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1b2748" />
                <XAxis dataKey="date" stroke="#8a98c0" tick={{ fontSize: 11 }} />
                <YAxis stroke="#8a98c0" />
                <Tooltip contentStyle={{ background: "#0b1429", border: "1px solid #1b2748", color: "#fff" }} />
                <Legend verticalAlign="top" align="right" iconType="square" wrapperStyle={{ paddingBottom: 8 }} />
                <Line type="monotone" dataKey="count" stroke="#5da8ff" strokeWidth={2.5} dot={{ r: 4, fill: "#5da8ff" }} name="Call Volume" />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </section>
      </div>

      <section className="panel p-5">
        <h3 className="text-base font-semibold text-white mb-1">Case Types</h3>
        <div className="text-xs text-[color:var(--muted)] mb-3">This Month</div>
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 items-center">
          <div className="h-[280px] lg:col-span-2">
            <ResponsiveContainer>
              <PieChart>
                <Pie
                  data={kpis.case_types}
                  dataKey="count"
                  nameKey="type"
                  cx="50%"
                  cy="50%"
                  innerRadius={60}
                  outerRadius={120}
                  paddingAngle={1}
                  stroke="#0b1429"
                  strokeWidth={2}
                >
                  {kpis.case_types.map((_, i) => <Cell key={i} fill={PIE_COLORS[i % PIE_COLORS.length]} />)}
                </Pie>
                <Tooltip contentStyle={{ background: "#0b1429", border: "1px solid #1b2748", color: "#fff" }} />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <ul className="space-y-2">
            {kpis.case_types.length === 0 && <li className="text-sm text-[color:var(--muted)]">No cases yet. <Link href="/call" className="text-[color:var(--accent)]">Start a call →</Link></li>}
            {kpis.case_types.map((t: any, i: number) => (
              <li key={t.type} className="flex items-center gap-3 text-sm">
                <span className="inline-block h-3 w-3 rounded-sm" style={{ background: PIE_COLORS[i % PIE_COLORS.length] }} />
                <span className="text-white flex-1">{t.type}</span>
                <span className="text-[color:var(--muted)]">{t.count}</span>
              </li>
            ))}
          </ul>
        </div>
      </section>
    </div>
  );
}

function Kpi({ value, label, suffix, trend }: { value: string; label: string; suffix?: string; trend?: "up" | "down" }) {
  return (
    <div className="panel p-5">
      <div className="flex items-baseline gap-2">
        <div className="kpi-num">{value}</div>
        {suffix && <div className="text-sm text-[color:var(--muted)]">{suffix}</div>}
        {trend === "down" && <span className="text-[color:var(--bad)] text-xs">▼</span>}
        {trend === "up" && <span className="text-[color:var(--good)] text-xs">▲</span>}
      </div>
      <div className="text-sm text-[color:var(--muted)] mt-1 leading-snug">{label}</div>
    </div>
  );
}
