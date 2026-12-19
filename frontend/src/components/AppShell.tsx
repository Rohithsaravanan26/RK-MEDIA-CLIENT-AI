"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  ArrowLeft,
  Home,
  LogOut,
  MessageCircle,
  PauseCircle,
  PlayCircle,
  Search,
  Send,
  Settings,
  Sparkles,
  Users,
} from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useRealtime } from "@/lib/realtime";
import { StatusBadge } from "./StatusBadge";

export const MAIN_NAV = [
  { href: "/", label: "Home", icon: Home, shortcut: "H" },
  { href: "/leads", label: "Clients", icon: Users, shortcut: "C" },
  { href: "/messages", label: "Quick Send", icon: Send, shortcut: "S", badgeKey: "quick_send" as const },
  { href: "/inbox", label: "Replies & Deals", icon: MessageCircle, shortcut: "R", badgeKey: "replies" as const },
  { href: "/settings", label: "Setup & Tools", icon: Settings, shortcut: "T" },
];

const SUB_TOOLS = [
  { href: "/integrations", label: "Connections (Gmail / Telegram)" },
  { href: "/discovery", label: "Find New Clients" },
  { href: "/campaigns", label: "Follow-up Sequences" },
  { href: "/analytics", label: "Reports & Charts" },
  { href: "/compliance", label: "Safety & Rules" },
  { href: "/notifications", label: "All Alerts" },
];

const SECONDARY_ROUTES = ["/integrations", "/discovery", "/campaigns", "/research", "/analytics", "/compliance", "/notifications"];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, logout } = useAuth();
  const { connected, badges, autopilotStep, refreshBadges, pushToast } = useRealtime();
  const [query, setQuery] = useState("");
  const [clientHits, setClientHits] = useState<any[]>([]);
  const dialogRef = useRef<HTMLDialogElement | null>(null);

  // Instant keyboard shortcuts: Ctrl/Cmd+K jump search, g+h/c/s/r/t roaming
  useEffect(() => {
    let gArmed = false;
    let gTimer: ReturnType<typeof setTimeout> | null = null;
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        dialogRef.current?.showModal();
        return;
      }
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      const k = e.key.toLowerCase();
      if (k === "g") {
        gArmed = true;
        if (gTimer) clearTimeout(gTimer);
        gTimer = setTimeout(() => { gArmed = false; }, 1200);
        return;
      }
      if (gArmed) {
        gArmed = false;
        const hit = MAIN_NAV.find((n) => n.shortcut.toLowerCase() === k);
        if (hit) router.push(hit.href);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      if (gTimer) clearTimeout(gTimer);
    };
  }, [router]);

  // Live search clients inside ⌘K palette
  useEffect(() => {
    const q = query.trim();
    if (!q) {
      setClientHits([]);
      return;
    }
    const timer = setTimeout(() => {
      apiFetch<any[]>(`/leads?q=${encodeURIComponent(q)}`).then((r) => setClientHits(r.slice(0, 5))).catch(() => {});
    }, 150);
    return () => clearTimeout(timer);
  }, [query]);

  const togglePause = async () => {
    const next = !badges.global_paused;
    await apiFetch("/system/kill-switch", {
      method: "POST",
      body: JSON.stringify({ paused: next, reason: next ? "Paused by owner" : "Resumed by owner" }),
    });
    pushToast(next ? "AI paused safely." : "AI resumed — running in real time.", next ? "warn" : "ok");
    refreshBadges();
  };

  const isActive = (href: string) => {
    if (href === "/") return pathname === "/";
    if (href === "/inbox") return pathname.startsWith("/inbox") || pathname.startsWith("/pipeline");
    if (href === "/settings") return pathname.startsWith("/settings") || SECONDARY_ROUTES.some((r) => pathname.startsWith(r));
    return pathname.startsWith(href);
  };

  const isSubToolPage = SECONDARY_ROUTES.some((r) => pathname.startsWith(r));
  const navMatches = [...MAIN_NAV, ...SUB_TOOLS].filter((x) => x.label.toLowerCase().includes(query.trim().toLowerCase()));

  return (
    <div className="flex min-h-screen bg-[#0b0d12]">
      {/* Calm Minimal Desktop Sidebar */}
      <aside className="hidden w-60 shrink-0 border-r border-[#1f2430] bg-[#0d1017] lg:flex lg:flex-col">
        <div className="flex h-16 items-center gap-2.5 px-5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-zinc-100 text-xs font-bold text-zinc-950">RK</div>
          <div>
            <div className="text-sm font-semibold tracking-tight text-white">RK Media Works</div>
            <div className="flex items-center gap-1.5 text-[11px] text-zinc-500">
              <span className={`h-1.5 w-1.5 rounded-full ${connected ? "bg-emerald-400 animate-pulse" : "bg-zinc-600"}`} />
              {connected ? "Live real-time" : "Connecting..."}
            </div>
          </div>
        </div>

        <nav aria-label="Main navigation" className="flex-1 space-y-1 px-3 py-3">
          {MAIN_NAV.map(({ href, label, icon: Icon, shortcut, badgeKey }) => {
            const active = isActive(href);
            const count = badgeKey ? badges[badgeKey] : 0;
            return (
              <Link
                key={href}
                href={href}
                className={`group flex items-center justify-between rounded-xl px-3.5 py-2.5 text-sm font-medium transition ${
                  active ? "bg-[#1a1f2b] text-white" : "text-zinc-400 hover:bg-[#141821] hover:text-zinc-200"
                }`}
              >
                <span className="flex items-center gap-3">
                  <Icon className={`h-4 w-4 ${active ? "text-emerald-400" : "text-zinc-500 group-hover:text-zinc-300"}`} />
                  {label}
                </span>
                {count > 0 ? (
                  <span className="font-mono-num rounded-full bg-emerald-500/20 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
                    {count}
                  </span>
                ) : (
                  <kbd className="hidden text-[10px] text-zinc-600 group-hover:inline">G {shortcut}</kbd>
                )}
              </Link>
            );
          })}
        </nav>

        <div className="border-t border-[#1f2430] p-4">
          <div className="flex items-center justify-between gap-2">
            <div className="min-w-0">
              <div className="truncate text-xs font-medium text-zinc-200">{user?.full_name || "Rohith"}</div>
              <div className="truncate text-[11px] text-zinc-500">$0/mo · AI Autopilot</div>
            </div>
            <button onClick={logout} title="Sign out" className="rounded-lg p-1.5 text-zinc-500 hover:bg-zinc-800 hover:text-zinc-200 cursor-pointer">
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>
      </aside>

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col pb-20 lg:pb-0">
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-3 border-b border-[#1f2430] bg-[#0b0d12]/90 px-4 backdrop-blur-md lg:px-8">
          <div className="flex items-center gap-2.5">
            {isSubToolPage ? (
              <Link href="/settings" className="inline-flex items-center gap-1 rounded-lg border border-[#232836] bg-[#131720] px-2.5 py-1 text-xs text-zinc-300 hover:text-white">
                <ArrowLeft className="h-3.5 w-3.5" /> Back
              </Link>
            ) : null}
            <button
              onClick={() => dialogRef.current?.showModal()}
              className="flex items-center gap-2 rounded-full border border-[#232836] bg-[#131720] px-3.5 py-1.5 text-xs text-zinc-400 transition hover:border-[#343c50] hover:text-zinc-200 cursor-pointer"
            >
              <Search className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Search clients or jump anywhere...</span>
              <span className="sm:hidden">Search...</span>
              <kbd className="hidden rounded bg-zinc-800 px-1.5 py-0.5 text-[10px] text-zinc-400 sm:inline">⌘K</kbd>
            </button>
          </div>

          <div className="flex items-center gap-2">
            <StatusBadge value={badges.execution_mode} />
            <button
              onClick={togglePause}
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium transition cursor-pointer ${
                badges.global_paused
                  ? "border-rose-500/40 bg-rose-500/15 text-rose-300"
                  : "border-[#2a3040] bg-[#131720] text-zinc-300 hover:border-amber-500/40"
              }`}
            >
              {badges.global_paused ? <PlayCircle className="h-3.5 w-3.5" /> : <PauseCircle className="h-3.5 w-3.5" />}
              <span className="hidden sm:inline">{badges.global_paused ? "Resume AI" : "Pause AI"}</span>
            </button>
          </div>
        </header>

        {/* Live Real-Time AI Working Ticker */}
        {autopilotStep ? (
          <div className="flex items-center gap-2.5 border-b border-emerald-500/20 bg-emerald-500/10 px-4 py-2 text-xs text-emerald-200 lg:px-8">
            <Sparkles className="h-3.5 w-3.5 shrink-0 animate-pulse" />
            <span className="font-medium">AI working ({autopilotStep.step}/{autopilotStep.total}):</span>
            <span className="truncate">{autopilotStep.message}</span>
          </div>
        ) : null}

        <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-6 lg:px-8 lg:py-8">{children}</main>
      </div>

      {/* Thumb-Friendly Mobile Bottom Navigation Bar */}
      <nav aria-label="Mobile navigation" className="fixed inset-x-0 bottom-0 z-40 grid grid-cols-5 border-t border-[#1f2430] bg-[#0d1017]/95 backdrop-blur-md lg:hidden">
        {MAIN_NAV.map(({ href, label, icon: Icon, badgeKey }) => {
          const active = isActive(href);
          const count = badgeKey ? badges[badgeKey] : 0;
          return (
            <Link key={href} href={href} className={`relative flex flex-col items-center gap-1 py-2.5 text-[10px] font-medium ${active ? "text-emerald-400" : "text-zinc-500"}`}>
              <Icon className="h-4.5 w-4.5" />
              <span className="truncate">{label.split(" ")[0]}</span>
              {count > 0 ? (
                <span className="font-mono-num absolute right-3 top-1.5 rounded-full bg-emerald-500 px-1.5 text-[9px] font-bold text-zinc-950">
                  {count}
                </span>
              ) : null}
            </Link>
          );
        })}
      </nav>

      {/* Universal Smart Quick-Jump Palette (Pages + Live Clients!) */}
      <dialog
        ref={dialogRef}
        className="w-full max-w-lg rounded-2xl border border-[#2a3142] bg-[#10141c] p-0 text-zinc-100 shadow-2xl"
        onClick={(e) => { if (e.target === dialogRef.current) dialogRef.current?.close(); }}
      >
        <div className="flex items-center gap-2 border-b border-[#1f2430] px-4 py-3">
          <Search className="h-4 w-4 text-zinc-500" />
          <input
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search any client or page..."
            className="w-full bg-transparent text-sm text-white outline-none placeholder:text-zinc-500"
          />
        </div>
        <div className="max-h-80 overflow-y-auto p-2">
          {clientHits.length > 0 ? (
            <div className="mb-2">
              <div className="px-2.5 py-1 text-[10px] font-semibold uppercase tracking-wider text-zinc-500">Clients</div>
              {clientHits.map((c) => (
                <button
                  key={c.id}
                  onClick={() => {
                    dialogRef.current?.close();
                    setQuery("");
                    router.push(`/leads?open=${c.id}`);
                  }}
                  className="flex w-full items-center justify-between rounded-xl px-3 py-2 text-left text-sm text-zinc-200 hover:bg-[#1a1f2b] cursor-pointer"
                >
                  <span className="truncate">{c.display_name}</span>
                  <span className="font-mono-num text-[11px] text-zinc-500">{c.country_code} · {c.latest_score}</span>
                </button>
              ))}
            </div>
          ) : null}
          <div className="px-2.5 py-1 text-[10px] font-semibold uppercase tracking-wider text-zinc-500">Pages</div>
          {navMatches.map((item) => (
            <button
              key={item.href}
              onClick={() => {
                dialogRef.current?.close();
                setQuery("");
                router.push(item.href);
              }}
              className="flex w-full items-center justify-between rounded-xl px-3 py-2 text-left text-sm text-zinc-300 hover:bg-[#1a1f2b] hover:text-white cursor-pointer"
            >
              <span>{item.label}</span>
              <span className="text-[11px] text-zinc-600">Go →</span>
            </button>
          ))}
        </div>
      </dialog>
    </div>
  );
}
