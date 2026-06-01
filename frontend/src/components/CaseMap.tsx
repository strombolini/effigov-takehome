"use client";

// Live triage map for the EffiGov dashboard.
//
// - Renders every case with an `address` as a pin on an OpenStreetMap base.
// - Live callers (`is_live === true`) get a red pulsing dot; closed cases get
//   a quiet blue dot.
// - The only label shown on a marker is the case's `description` (falls back
//   to `issue_type` when no description has been collected yet) — no caller
//   name, no department, no status badge.
// - Geocoding goes through the public Nominatim service (one-time per
//   address, cached in localStorage) so we never hit it on a re-render.
//
// We use raw Leaflet via `useEffect` (no react-leaflet) to keep deps small and
// because Leaflet needs the DOM — running it inside an effect avoids any SSR
// dance.

import { useEffect, useMemo, useRef } from "react";
import type { Case } from "@/lib/api";
import "leaflet/dist/leaflet.css";

const CACHE_KEY = "effigov.geocache.v1";
const SF_CENTER: [number, number] = [37.7749, -122.4194];
const SF_ZOOM = 12;

type LatLng = { lat: number; lng: number };

function loadCache(): Record<string, LatLng> {
  if (typeof window === "undefined") return {};
  try {
    return JSON.parse(localStorage.getItem(CACHE_KEY) || "{}");
  } catch {
    return {};
  }
}

function saveCache(c: Record<string, LatLng>) {
  try {
    localStorage.setItem(CACHE_KEY, JSON.stringify(c));
  } catch {}
}

async function geocode(address: string): Promise<LatLng | null> {
  // Bias to San Francisco so vague addresses ("Folsom and 4th") still land.
  const q = encodeURIComponent(`${address}, San Francisco, CA`);
  const url = `https://nominatim.openstreetmap.org/search?format=json&limit=1&q=${q}`;
  try {
    const r = await fetch(url, { headers: { Accept: "application/json" } });
    if (!r.ok) return null;
    const arr = (await r.json()) as { lat: string; lon: string }[];
    if (!arr.length) return null;
    return { lat: parseFloat(arr[0].lat), lng: parseFloat(arr[0].lon) };
  } catch {
    return null;
  }
}

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

function liveIcon(text: string) {
  // Two stacked spans: an absolute ping behind, and a solid dot in front.
  // The text bubble pops out beside the dot.
  return `
    <div class="effigov-pin live">
      <span class="effigov-pulse"></span>
      <span class="effigov-dot"></span>
      <span class="effigov-label">${escapeHtml(text)}</span>
    </div>`;
}

function staticIcon(text: string) {
  return `
    <div class="effigov-pin">
      <span class="effigov-dot static"></span>
      <span class="effigov-label">${escapeHtml(text)}</span>
    </div>`;
}

function escapeHtml(s: string): string {
  return s
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

export default function CaseMap({ cases }: { cases: Case[] }) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<any>(null);
  const markersRef = useRef<Map<number, any>>(new Map());

  // Stable subset — only cases worth plotting (need an address) and the bits
  // we render. This keeps the effect's deps tight.
  const points = useMemo(
    () =>
      cases
        .filter((c) => !!c.address)
        .map((c) => ({
          id: c.id,
          address: c.address!,
          label: (c.description || c.issue_type || c.address || "").trim(),
          live: !!c.is_live,
        })),
    [cases]
  );

  // Mount the map once.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      const L = (await import("leaflet")).default;
      if (cancelled || !containerRef.current || mapRef.current) return;
      const map = L.map(containerRef.current, {
        center: SF_CENTER,
        zoom: SF_ZOOM,
        zoomControl: true,
        attributionControl: true,
      });
      L.tileLayer(
        // CartoDB dark matter tiles — match the dashboard's navy theme.
        "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png",
        {
          maxZoom: 19,
          attribution: '&copy; OpenStreetMap &copy; CARTO',
        }
      ).addTo(map);
      mapRef.current = map;
    })();
    return () => {
      cancelled = true;
      if (mapRef.current) {
        mapRef.current.remove();
        mapRef.current = null;
        markersRef.current.clear();
      }
    };
  }, []);

  // Sync markers on every case change.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      const L = (await import("leaflet")).default;
      const map = mapRef.current;
      if (!map) return;

      const cache = loadCache();
      const live = new Set(points.map((p) => p.id));

      // Remove markers for cases that no longer exist.
      for (const [id, mk] of markersRef.current) {
        if (!live.has(id)) {
          map.removeLayer(mk);
          markersRef.current.delete(id);
        }
      }

      for (const p of points) {
        const html = p.live ? liveIcon(p.label) : staticIcon(p.label);
        const icon = L.divIcon({
          html,
          className: "effigov-divicon",
          iconSize: [12, 12],
          iconAnchor: [6, 6],
        });

        const existing = markersRef.current.get(p.id);
        let ll: LatLng | null = cache[p.address] ?? null;
        if (!ll) {
          ll = await geocode(p.address);
          if (cancelled) return;
          if (ll) {
            cache[p.address] = ll;
            saveCache(cache);
          }
        }
        if (!ll) continue;

        if (existing) {
          existing.setIcon(icon);
          existing.setLatLng([ll.lat, ll.lng]);
        } else {
          const mk = L.marker([ll.lat, ll.lng], { icon }).addTo(map);
          markersRef.current.set(p.id, mk);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [points]);

  return (
    <div className="panel overflow-hidden">
      <div className="flex items-center justify-between px-4 py-3 border-b border-[color:var(--border)]">
        <h2 className="text-sm font-semibold text-white">Active map</h2>
        <div className="text-[11px] text-[color:var(--muted)]">
          {points.filter((p) => p.live).length} live · {points.length} on map
        </div>
      </div>
      <div ref={containerRef} className="w-full h-[360px] effigov-map" />
      <style jsx global>{`
        .effigov-map { background: #0a1226; }
        .leaflet-container { background: transparent; font: inherit; }
        .leaflet-control-zoom a {
          background: #0f1a36 !important;
          color: #e6ecff !important;
          border-color: #1b2748 !important;
        }
        .leaflet-control-attribution {
          background: rgba(11, 20, 41, 0.75) !important;
          color: #8a98c0 !important;
        }
        .leaflet-control-attribution a { color: #9cc7ff !important; }

        .effigov-divicon { background: transparent !important; border: none !important; }
        .effigov-pin {
          position: relative;
          display: inline-flex;
          align-items: center;
          gap: 6px;
          pointer-events: auto;
          white-space: nowrap;
        }
        .effigov-dot {
          position: relative;
          width: 12px;
          height: 12px;
          border-radius: 999px;
          background: #5da8ff;
          box-shadow: 0 0 0 2px rgba(93, 168, 255, 0.25);
        }
        .effigov-dot.static { background: #94a3b8; box-shadow: 0 0 0 2px rgba(148, 163, 184, 0.2); }
        .effigov-pin.live .effigov-dot {
          background: #ef4444;
          box-shadow: 0 0 0 2px rgba(239, 68, 68, 0.35);
        }
        .effigov-pulse {
          position: absolute;
          left: 0; top: 0;
          width: 12px;
          height: 12px;
          border-radius: 999px;
          background: rgba(239, 68, 68, 0.55);
          animation: effigov-ping 1.6s cubic-bezier(0, 0, 0.2, 1) infinite;
        }
        @keyframes effigov-ping {
          0%   { transform: scale(1);   opacity: 0.7; }
          80%  { transform: scale(2.6); opacity: 0;   }
          100% { transform: scale(2.6); opacity: 0;   }
        }
        .effigov-label {
          background: rgba(11, 20, 41, 0.85);
          border: 1px solid #1b2748;
          color: #e6ecff;
          border-radius: 6px;
          padding: 2px 7px;
          font-size: 11px;
          line-height: 1.3;
          max-width: 220px;
          overflow: hidden;
          text-overflow: ellipsis;
        }
      `}</style>
    </div>
  );
}
