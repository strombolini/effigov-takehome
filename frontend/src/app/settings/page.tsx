"use client";

import { useEffect, useState } from "react";
import { BACKEND_URL } from "@/lib/api";

export default function SettingsPage() {
  const [orgName, setOrgName] = useState("City of San Francisco");
  const [greeting, setGreeting] = useState("Thank you for calling San Francisco City Services. How can I help you today?");
  const [emergency, setEmergency] = useState(true);
  const [callbackText, setCallbackText] = useState(true);
  const [maxCall, setMaxCall] = useState(10);
  const [saved, setSaved] = useState(false);

  useEffect(() => { if (saved) { const t = setTimeout(() => setSaved(false), 1800); return () => clearTimeout(t); } }, [saved]);

  return (
    <div className="space-y-6 max-w-3xl">
      <div>
        <div className="text-sm text-[color:var(--muted)]">Configuration</div>
        <h1 className="text-3xl font-bold tracking-tight text-white">Settings</h1>
        <div className="text-sm text-[color:var(--muted)] mt-1">Tune the agent persona and operational defaults.</div>
      </div>

      <section className="panel p-5 space-y-4">
        <h2 className="text-sm font-semibold text-white">Jurisdiction</h2>
        <Field label="Organization">
          <input value={orgName} onChange={(e) => setOrgName(e.target.value)} className={inputCls} />
        </Field>
        <Field label="Default time zone">
          <input value="America/Los_Angeles" readOnly className={inputCls} />
        </Field>
      </section>

      <section className="panel p-5 space-y-4">
        <h2 className="text-sm font-semibold text-white">Voice agent</h2>
        <Field label="Greeting">
          <textarea value={greeting} onChange={(e) => setGreeting(e.target.value)} rows={3} className={inputCls + " font-normal"} />
        </Field>
        <Field label="STT / LLM / TTS">
          <div className="grid grid-cols-3 gap-3">
            <input value="Deepgram nova-3" readOnly className={inputCls} />
            <input value="OpenAI gpt-4o-mini" readOnly className={inputCls} />
            <input value="Cartesia sonic-3" readOnly className={inputCls} />
          </div>
        </Field>
        <Field label="Maximum call duration (minutes)">
          <input type="number" value={maxCall} onChange={(e) => setMaxCall(parseInt(e.target.value || "0"))} className={inputCls + " w-32"} />
        </Field>
      </section>

      <section className="panel p-5 space-y-4">
        <h2 className="text-sm font-semibold text-white">Routing & safety</h2>
        <Toggle label="Direct life-threatening emergencies to 911" checked={emergency} onChange={setEmergency} />
        <Toggle label="Offer status text-message after a case is opened" checked={callbackText} onChange={setCallbackText} />
      </section>

      <section className="panel p-5 space-y-3">
        <h2 className="text-sm font-semibold text-white">API endpoint</h2>
        <div className="text-sm text-[color:var(--muted)]">Backend the dashboard talks to.</div>
        <input value={BACKEND_URL} readOnly className={inputCls + " font-mono text-xs"} />
      </section>

      <div className="flex items-center gap-3">
        <button
          onClick={() => setSaved(true)}
          className="px-4 py-2 rounded-lg bg-[color:var(--accent-strong)] hover:bg-[color:var(--accent)] text-sm font-medium text-white"
        >
          Save changes
        </button>
        {saved && <span className="text-sm text-[color:var(--good)]">Saved.</span>}
      </div>
    </div>
  );
}

const inputCls = "bg-[color:var(--panel)] border border-[color:var(--border)] rounded-lg px-3 py-2 text-sm text-white outline-none focus:border-[color:var(--accent)] w-full";

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <div className="text-[11px] uppercase tracking-wider text-[color:var(--muted)] mb-1.5">{label}</div>
      {children}
    </div>
  );
}

function Toggle({ label, checked, onChange }: { label: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="flex items-center justify-between gap-4 cursor-pointer">
      <span className="text-sm text-white">{label}</span>
      <button
        type="button"
        onClick={() => onChange(!checked)}
        className={`relative h-5 w-9 rounded-full transition ${checked ? "bg-[color:var(--accent)]" : "bg-white/10"}`}
        aria-pressed={checked}
      >
        <span className={`absolute top-0.5 h-4 w-4 rounded-full bg-white transition-all ${checked ? "left-[18px]" : "left-0.5"}`} />
      </button>
    </label>
  );
}
