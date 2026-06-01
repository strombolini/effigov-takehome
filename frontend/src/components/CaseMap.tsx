"use client";

// Live triage map for the EffiGov dashboard.
//
// - Cases come with server-side geocoded `lat`/`lng` (the backend's
//   GeocoderWorker resolves addresses via Nominatim once and caches the
//   result on the case row). The map never geocodes anything itself.
// - Markers are grouped with `leaflet.markercluster` so a fully zoomed-out
//   view collapses overlapping pins into clean count bubbles instead of a
//   pile of dots. Zooming in spreads them out.
// - Live callers (is_live === true) get a red pulsing dot.
// - The short text description is shown in a click popup (not always-on).

import { useEffect, useMemo, useRef } from "react";
import type { Case } from "@/lib/api";
import "leaflet/dist/leaflet.css";
import "leaflet.markercluster/dist/MarkerCluster.css";
import "leaflet.markercluster/dist/MarkerCluster.Default.css";

const SF_CENTER: [number, number] = [37.7749, -122.4194];
const SF_ZOOM = 12;

function escapeHtml(s: string): string {
  return s
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function liveIconHtml() {
  return `
    <div class="effigov-pin live">
      <span class="effigov-pulse"></span>
      <span class="effigov-dot"></span>
    </div>`;
}

function staticIconHtml() {
  return `
    <div class="effigov-pin">
      <span class="effigov-dot static"></span>
    </div>`;
}

export default function CaseMap({ cases }: { cases: Case[] }) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<any>(null);
  const clusterRef = useRef<any>(null);
  const markersRef = useRef<Map<number, any>>(new Map());

  // Only cases with server-side coordinates are plottable.
  const points = useMemo(
    () =>
      cases
        .filter((c) => typeof c.lat === "number" && typeof c.lng === "number")
        .map((c) => ({
          id: c.id,
          lat: c.lat as number,
          lng: c.lng as number,
          label: (c.description || c.issue_type || c.address || "").trim() || "(no description)",
          live: !!c.is_live,
        })),
    [cases]
  );

  // Mount the map + cluster group once.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      const L = (await import("leaflet")).default;
      await import("leaflet.markercluster");
      if (cancelled || !containerRef.current || mapRef.current) return;

      const map = L.map(containerRef.current, {
        center: SF_CENTER,
        zoom: SF_ZOOM,
        zoomControl: true,
        attributionControl: true,
      });
      L.tileLayer(
        "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png",
        { maxZoom: 19, attribution: "&copy; OpenStreetMap &copy; CARTO" }
      ).addTo(map);

      const cluster = (L as any).markerClusterGroup({
        showCoverageOnHover: false,
        spiderfyOnMaxZoom: true,
        disableClusteringAtZoom: 17,
        maxClusterRadius: 45,
        iconCreateFunction: (c: any) => {
          const n = c.getChildCount();
          const liveInside = c
            .getAllChildMarkers()
            .some((m: any) => m.options._effigov_live);
          const cls = liveInside ? "effigov-cluster live" : "effigov-cluster";
          return L.divIcon({
            html: `<div class="${cls}"><span>${n}</span></div>`,
            className: "effigov-cluster-icon",
            iconSize: [40, 40],
          });
        },
      });
      cluster.addTo(map);

      mapRef.current = map;
      clusterRef.current = cluster;
    })();
    return () => {
      cancelled = true;
      if (mapRef.current) {
        mapRef.current.remove();
        mapRef.current = null;
        clusterRef.current = null;
        markersRef.current.clear();
      }
    };
  }, []);

  // Sync markers on every points change. Diffs against the existing set so
  // re-renders are O(changed) — no full re-mount.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      const L = (await import("leaflet")).default;
      if (cancelled) return;
      // The mount effect may not have finished initializing the cluster group
      // yet (dynamic imports race). Poll briefly for it before bailing.
      let cluster = clusterRef.current;
      for (let i = 0; !cluster && i < 50; i++) {
        await new Promise((r) => setTimeout(r, 100));
        if (cancelled) return;
        cluster = clusterRef.current;
      }
      if (!cluster) return;

      const seen = new Set<number>();
      for (const p of points) {
        seen.add(p.id);
        const icon = L.divIcon({
          html: p.live ? liveIconHtml() : staticIconHtml(),
          className: "effigov-divicon",
          iconSize: [14, 14],
          iconAnchor: [7, 7],
        });
        const existing = markersRef.current.get(p.id);
        if (existing) {
          existing.setLatLng([p.lat, p.lng]);
          existing.setIcon(icon);
          existing.options._effigov_live = p.live;
          // Refresh the popup text in case the description changed.
          if (existing.getPopup()) existing.setPopupContent(escapeHtml(p.label));
          else existing.bindPopup(escapeHtml(p.label), { closeButton: false });
        } else {
          const mk = L.marker([p.lat, p.lng], { icon, _effigov_live: p.live } as any);
          mk.bindPopup(escapeHtml(p.label), { closeButton: false });
          cluster.addLayer(mk);
          markersRef.current.set(p.id, mk);
        }
      }

      // Remove markers for cases that disappeared.
      for (const [id, mk] of markersRef.current) {
        if (!seen.has(id)) {
          cluster.removeLayer(mk);
          markersRef.current.delete(id);
        }
      }

      // After clustering refresh, ensure the cluster re-renders so size/color
      // updates immediately (this is what gives us "autoscaling that doesn't
      // bloat or interfere" when zoomed out).
      cluster.refreshClusters();
    })();
    return () => {
      cancelled = true;
    };
  }, [points]);

  const total = cases.length;
  const plotted = points.length;
  const liveCount = points.filter((p) => p.live).length;

  return (
    <div className="panel overflow-hidden">
      <div className="flex items-center justify-between px-4 py-3 border-b border-[color:var(--border)]">
        <h2 className="text-sm font-semibold text-white">Active map</h2>
        <div className="text-[11px] text-[color:var(--muted)]">
          {liveCount} live · {plotted} pinned · {total - plotted} pending geocode
        </div>
      </div>
      <div ref={containerRef} className="w-full h-[380px] effigov-map" />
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
        .leaflet-popup-content-wrapper {
          background: rgba(11, 20, 41, 0.95);
          color: #e6ecff;
          border: 1px solid #1b2748;
          box-shadow: 0 10px 30px -10px rgba(0,0,0,0.6);
        }
        .leaflet-popup-content { margin: 8px 12px; font-size: 12px; line-height: 1.4; max-width: 220px; }
        .leaflet-popup-tip { background: rgba(11, 20, 41, 0.95); border: 1px solid #1b2748; }

        .effigov-divicon, .effigov-cluster-icon {
          background: transparent !important; border: none !important;
        }

        .effigov-pin { position: relative; width: 14px; height: 14px; }
        .effigov-dot {
          position: absolute; left: 0; top: 0;
          width: 14px; height: 14px;
          border-radius: 999px;
          background: #5da8ff;
          box-shadow: 0 0 0 2px rgba(93, 168, 255, 0.30), 0 0 0 4px rgba(0,0,0,0.35);
        }
        .effigov-dot.static {
          background: #94a3b8;
          box-shadow: 0 0 0 2px rgba(148, 163, 184, 0.25), 0 0 0 4px rgba(0,0,0,0.35);
        }
        .effigov-pin.live .effigov-dot {
          background: #ef4444;
          box-shadow: 0 0 0 2px rgba(239, 68, 68, 0.4), 0 0 0 4px rgba(0,0,0,0.35);
        }
        .effigov-pulse {
          position: absolute; left: 0; top: 0;
          width: 14px; height: 14px;
          border-radius: 999px;
          background: rgba(239, 68, 68, 0.55);
          animation: effigov-ping 1.6s cubic-bezier(0,0,0.2,1) infinite;
        }
        @keyframes effigov-ping {
          0%   { transform: scale(1);   opacity: 0.7; }
          80%  { transform: scale(2.8); opacity: 0;   }
          100% { transform: scale(2.8); opacity: 0;   }
        }

        /* Cluster bubbles — replace Leaflet's default neon green with our
           navy/blue scheme. Live clusters glow red. */
        .marker-cluster-small,
        .marker-cluster-medium,
        .marker-cluster-large { background: transparent !important; }
        .marker-cluster-small div,
        .marker-cluster-medium div,
        .marker-cluster-large div { background: transparent !important; }
        .effigov-cluster {
          width: 40px; height: 40px;
          display: flex; align-items: center; justify-content: center;
          border-radius: 999px;
          background: rgba(93, 168, 255, 0.18);
          border: 1.5px solid rgba(93, 168, 255, 0.65);
          color: #e6ecff;
          font-size: 12px; font-weight: 700;
          box-shadow: 0 0 0 4px rgba(93, 168, 255, 0.10), 0 4px 14px -4px rgba(0,0,0,0.6);
        }
        .effigov-cluster.live {
          background: rgba(239, 68, 68, 0.18);
          border-color: rgba(239, 68, 68, 0.7);
          box-shadow: 0 0 0 4px rgba(239, 68, 68, 0.10), 0 4px 14px -4px rgba(0,0,0,0.6);
          animation: effigov-cluster-pulse 1.6s ease-in-out infinite;
        }
        @keyframes effigov-cluster-pulse {
          0%, 100% { box-shadow: 0 0 0 4px rgba(239, 68, 68, 0.08), 0 4px 14px -4px rgba(0,0,0,0.6); }
          50%      { box-shadow: 0 0 0 8px rgba(239, 68, 68, 0.16), 0 4px 14px -4px rgba(0,0,0,0.6); }
        }
      `}</style>
    </div>
  );
}
