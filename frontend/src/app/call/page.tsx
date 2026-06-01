"use client";

import { useEffect, useState } from "react";
import {
  LiveKitRoom,
  RoomAudioRenderer,
  StartAudio,
  useVoiceAssistant,
  useRoomContext,
  BarVisualizer,
} from "@livekit/components-react";
import { DisconnectReason, RoomEvent } from "livekit-client";
import "@livekit/components-styles";
import { api } from "@/lib/api";

function CallControls({ onEnded }: { onEnded: (reason: string) => void }) {
  const { state, audioTrack } = useVoiceAssistant();
  const room = useRoomContext();

  // When the agent hangs up (via EndCallTool → room deletion) or any other
  // disconnect happens, surface a clean "Call ended" state.
  useEffect(() => {
    const handler = (reason?: DisconnectReason) => {
      onEnded(
        reason === DisconnectReason.ROOM_DELETED
          ? "Effie hung up — the case is in the dashboard."
          : "Call ended."
      );
    };
    room?.on(RoomEvent.Disconnected, handler);
    return () => { room?.off(RoomEvent.Disconnected, handler); };
  }, [room, onEnded]);

  return (
    <div className="panel p-8 flex flex-col items-center gap-6">
      <div className="text-sm text-[color:var(--muted)] uppercase tracking-wider">Effie · San Francisco City Services</div>
      <div className="text-xs text-[color:var(--accent)]">Status: {state}</div>
      <div className="h-32 w-full max-w-md">
        <BarVisualizer trackRef={audioTrack} state={state} barCount={9} options={{ minHeight: 8 }} />
      </div>
      <StartAudio label="Click to allow audio" />
      <div className="flex gap-3">
        <button
          onClick={() => room?.disconnect()}
          className="px-4 py-2 rounded-lg bg-[color:var(--bad)]/20 border border-[color:var(--bad)]/40 text-[color:var(--bad)] hover:bg-[color:var(--bad)]/30 text-sm font-medium"
        >
          Hang up
        </button>
      </div>
      <div className="text-sm text-[color:var(--muted)] text-center max-w-md">
        Speak naturally. Effie will greet you and take your service request. The case appears in the dashboard the moment it's opened.
      </div>
    </div>
  );
}

function EndedScreen({ reason, onRestart }: { reason: string; onRestart: () => void }) {
  return (
    <div className="panel p-10 flex flex-col items-center gap-5 text-center">
      <div className="h-12 w-12 rounded-full bg-[color:var(--good)]/20 border border-[color:var(--good)]/40 flex items-center justify-center text-[color:var(--good)] text-xl">✓</div>
      <div className="text-xl font-semibold text-white">Call ended</div>
      <div className="text-sm text-[color:var(--muted)] max-w-md">{reason}</div>
      <div className="flex gap-3">
        <a href="/cases" className="px-4 py-2 rounded-lg bg-white/5 border border-[color:var(--border)] text-sm text-white">Open cases</a>
        <button
          onClick={onRestart}
          className="px-4 py-2 rounded-lg bg-[color:var(--accent)] hover:bg-[color:var(--accent-strong)] text-sm font-medium text-white"
        >
          Start a new call
        </button>
      </div>
    </div>
  );
}

export default function CallPage() {
  const [creds, setCreds] = useState<{ token: string; url: string; room: string } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [ended, setEnded] = useState<string | null>(null);
  const [sessionNonce, setSessionNonce] = useState(0);

  useEffect(() => {
    setEnded(null);
    api.token()
      .then(setCreds)
      .catch((e) => setErr(String(e)));
  }, [sessionNonce]);

  if (err) {
    return (
      <div className="panel p-6 text-sm">
        <div className="text-[color:var(--bad)] font-medium mb-2">Could not mint a LiveKit token.</div>
        <div className="text-[color:var(--muted)]">Make sure the backend is running on :8000 and livekit-server is up.</div>
        <pre className="text-xs mt-3 text-[color:var(--muted)]">{err}</pre>
      </div>
    );
  }
  if (!creds) return <div className="text-[color:var(--muted)]">Connecting…</div>;

  return (
    <div className="space-y-6">
      <div>
        <div className="text-sm text-[color:var(--muted)]">Demo</div>
        <h1 className="text-3xl font-bold tracking-tight text-white">Start a call</h1>
      </div>
      {ended ? (
        <EndedScreen
          reason={ended}
          onRestart={() => { setCreds(null); setSessionNonce((n) => n + 1); }}
        />
      ) : (
        <LiveKitRoom
          key={sessionNonce}
          serverUrl={creds.url}
          token={creds.token}
          connect
          audio
          video={false}
          className="space-y-4"
        >
          <CallControls onEnded={setEnded} />
          <RoomAudioRenderer />
        </LiveKitRoom>
      )}
      <div className="text-xs text-[color:var(--muted)]">Room: {creds.room}</div>
    </div>
  );
}
