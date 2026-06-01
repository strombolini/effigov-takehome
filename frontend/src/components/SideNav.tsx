"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  BarChart3,
  Inbox,
  LineChart as LineChartIcon,
  Phone,
  Plug,
  Settings,
} from "lucide-react";

const ITEMS = [
  { href: "/cases",        label: "Cases",        icon: Inbox,         match: (p: string) => p === "/cases" || p.startsWith("/cases/") },
  { href: "/triage",       label: "Triage",       icon: BarChart3,     match: (p: string) => p === "/triage" },
  { href: "/",             label: "Metrics",      icon: LineChartIcon, match: (p: string) => p === "/" },
  { href: "/integrations", label: "Integrations", icon: Plug,          match: (p: string) => p === "/integrations" },
  { href: "/settings",     label: "Settings",     icon: Settings,      match: (p: string) => p === "/settings" },
  { href: "/call",         label: "Start Call",   icon: Phone,         match: (p: string) => p === "/call" },
];

export default function SideNav() {
  const pathname = usePathname() || "/";
  return (
    <aside className="hidden md:flex md:flex-col w-52 shrink-0 border-r border-[color:var(--border)] p-3 gap-0.5">
      {ITEMS.map(({ href, label, icon: Icon, match }) => {
        const active = match(pathname);
        return (
          <Link
            key={label}
            href={href}
            className={
              "px-3 py-2 rounded-lg text-sm flex items-center gap-2.5 transition " +
              (active
                ? "bg-white/10 text-white border border-white/10"
                : "text-[color:var(--muted)] hover:text-white hover:bg-white/5 border border-transparent")
            }
          >
            <Icon className="h-4 w-4 shrink-0" strokeWidth={1.8} />
            <span>{label}</span>
          </Link>
        );
      })}
      <div className="mt-auto pt-4 pl-2 text-[11px] text-[color:var(--muted)]">v1.0 · Local</div>
    </aside>
  );
}
