// A red pulsing "LIVE" badge. Render only when a case currently has an active
// voice call.

export function LivePill({ size = "sm" }: { size?: "xs" | "sm" }) {
  const px = size === "xs" ? "px-1.5 py-0.5 text-[9px]" : "px-2 py-0.5 text-[10px]";
  const dot = size === "xs" ? "h-1.5 w-1.5" : "h-2 w-2";
  return (
    <span
      className={
        "inline-flex items-center gap-1.5 rounded-full font-semibold uppercase tracking-wider " +
        "border border-[color:var(--bad)]/45 bg-[color:var(--bad)]/15 text-[#ffb1b1] " +
        px
      }
    >
      <span className={`relative ${dot}`}>
        <span className={`absolute inset-0 rounded-full bg-[color:var(--bad)] animate-ping opacity-75`} />
        <span className={`relative block rounded-full bg-[color:var(--bad)] ${dot}`} />
      </span>
      Live
    </span>
  );
}
