"use client";

// Single shared WebSocket to the backend's /ws broadcast channel.
// Pages register a listener via useLiveStream(handler).

import { useEffect, useRef } from "react";
import { BACKEND_WS } from "./api";

export type LiveEvent =
  | { type: "hello"; subscribers: number }
  | { type: "case.created"; case: any }
  | { type: "case.updated"; case: any; changed?: string[] }
  | { type: "status.changed"; case_id: number; status: string; case: any }
  | { type: "transcript.appended"; case_id: number; entry: any }
  | { type: "call.live"; case_id: number; case: any }
  | { type: "call.ended"; case_id: number; case: any }
  | { type: "supervisor.flag"; case_id: number; reason: string; case: any };

type Handler = (e: LiveEvent) => void;

let socket: WebSocket | null = null;
let listeners = new Set<Handler>();
let reconnectTimer: ReturnType<typeof setTimeout> | null = null;

function connect() {
  if (typeof window === "undefined") return;
  if (socket && (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)) return;
  try {
    socket = new WebSocket(BACKEND_WS);
  } catch {
    scheduleReconnect();
    return;
  }
  socket.onmessage = (ev) => {
    try {
      const data = JSON.parse(ev.data) as LiveEvent;
      listeners.forEach((l) => {
        try { l(data); } catch {}
      });
    } catch {}
  };
  socket.onclose = scheduleReconnect;
  socket.onerror = () => { try { socket?.close(); } catch {} };
}

function scheduleReconnect() {
  if (reconnectTimer) return;
  reconnectTimer = setTimeout(() => {
    reconnectTimer = null;
    connect();
  }, 1500);
}

export function useLiveStream(handler: Handler) {
  const hRef = useRef(handler);
  hRef.current = handler;
  useEffect(() => {
    const fn: Handler = (e) => hRef.current(e);
    listeners.add(fn);
    connect();
    return () => { listeners.delete(fn); };
  }, []);
}
