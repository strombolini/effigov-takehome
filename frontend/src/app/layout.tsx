import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";
import SideNav from "@/components/SideNav";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "EffiGov — City Operations",
  description: "Voice AI for local government.",
};

function TopBar() {
  return (
    <header className="h-12 border-b border-[color:var(--border)] flex items-center justify-center relative bg-[color:var(--background)]/80 backdrop-blur z-10">
      <div className="flex items-center gap-2">
        <div className="h-5 w-5 rounded-md bg-gradient-to-br from-[#5da8ff] to-[#2563eb] flex items-center justify-center text-[10px] font-black text-white">E</div>
        <div className="text-white font-semibold tracking-tight">EffiGov</div>
      </div>
      <div className="absolute right-4 flex items-center gap-2 text-[11px] text-[color:var(--muted)]">
        <span className="inline-block h-1.5 w-1.5 rounded-full bg-[color:var(--good)] animate-pulse" />
        <span className="hidden sm:inline">Live</span>
      </div>
    </header>
  );
}

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body className={`${geistSans.variable} ${geistMono.variable} antialiased`}>
        <div className="flex flex-col min-h-screen">
          <TopBar />
          <div className="flex flex-1 min-h-0">
            <SideNav />
            <main className="flex-1 min-w-0 p-6 md:p-8">{children}</main>
          </div>
        </div>
      </body>
    </html>
  );
}
