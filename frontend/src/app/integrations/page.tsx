"use client";

import { useEffect, useState } from "react";
import { BACKEND_URL } from "@/lib/api";

type IntegrationStatus = "connected" | "available";
type Integration = {
  name: string;
  description: string;
  category: string;
  status: IntegrationStatus;
};

const INTEGRATIONS: Integration[] = [
  { name: "LiveKit",           category: "Voice",       description: "Voice agent runtime (STT/LLM/TTS pipeline).",                 status: "connected" },
  { name: "Deepgram nova-3",   category: "Speech",      description: "Real-time speech-to-text.",                                   status: "connected" },
  { name: "OpenAI GPT-4o",     category: "LLM",         description: "Reasoning + post-call summaries.",                            status: "connected" },
  { name: "Cartesia sonic-3",  category: "Voice",       description: "Low-latency text-to-speech for the agent.",                   status: "connected" },
  { name: "SQLite (local)",    category: "Storage",     description: "Case database for this local demo.",                          status: "connected" },
  { name: "SeeClickFix",       category: "311",         description: "Open & track municipal service requests.",                    status: "available" },
  { name: "ArcGIS Survey123",  category: "GIS",         description: "Spatial intake & jurisdiction lookups.",                      status: "available" },
  { name: "ServiceNow",        category: "CRM",         description: "Sync cases to the citywide ITSM platform.",                   status: "available" },
  { name: "Tyler Munis",       category: "ERP",         description: "Permit, billing, and finance lookups.",                       status: "available" },
  { name: "Twilio SIP Trunk",  category: "Telephony",   description: "Bridge calls from the city PBX.",                             status: "available" },
];

function Pill({ status }: { status: IntegrationStatus }) {
  if (status === "connected") {
    return <span className="badge badge-resolved">Connected</span>;
  }
  return <span className="badge" style={{ background: "rgba(138, 152, 192, 0.10)", color: "var(--muted)" }}>Available</span>;
}

export default function IntegrationsPage() {
  const [healthy, setHealthy] = useState<boolean | null>(null);
  useEffect(() => {
    fetch(`${BACKEND_URL}/healthz`).then((r) => setHealthy(r.ok)).catch(() => setHealthy(false));
  }, []);

  return (
    <div className="space-y-6">
      <div>
        <div className="text-sm text-[color:var(--muted)]">Configuration</div>
        <h1 className="text-3xl font-bold tracking-tight text-white">Integrations</h1>
        <div className="text-sm text-[color:var(--muted)] mt-1">Connect EffiGov to the municipal systems already in use.</div>
      </div>

      <section className="panel p-5">
        <h2 className="text-sm font-semibold text-white mb-3">System health</h2>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-sm">
          <Health label="Backend API"     ok={healthy ?? false} detail={BACKEND_URL} />
          <Health label="Voice runtime"   ok={true}             detail="LiveKit · ws://localhost:7880" />
          <Health label="Event stream"    ok={healthy ?? false} detail="WebSocket /ws" />
        </div>
      </section>

      <section className="panel p-5">
        <h2 className="text-sm font-semibold text-white mb-4">Connectors</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {INTEGRATIONS.map((it) => (
            <div key={it.name} className="border border-[color:var(--border)] bg-white/[0.02] rounded-lg p-4">
              <div className="flex items-center justify-between gap-2 mb-1">
                <div className="text-white font-medium">{it.name}</div>
                <Pill status={it.status} />
              </div>
              <div className="text-[11px] uppercase tracking-wider text-[color:var(--muted)] mb-2">{it.category}</div>
              <div className="text-sm text-[color:var(--muted)]">{it.description}</div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

function Health({ label, ok, detail }: { label: string; ok: boolean; detail: string }) {
  return (
    <div className="border border-[color:var(--border)] bg-white/[0.02] rounded-lg p-3">
      <div className="flex items-center gap-2 mb-1">
        <span className={`h-2 w-2 rounded-full ${ok ? "bg-[color:var(--good)]" : "bg-[color:var(--bad)]"}`} />
        <span className="text-sm text-white">{label}</span>
      </div>
      <div className="text-[11px] text-[color:var(--muted)]">{detail}</div>
    </div>
  );
}
