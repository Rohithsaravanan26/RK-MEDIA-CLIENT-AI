"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { BarChart3, Bell, Compass, PlugZap, RefreshCw, Rocket, ShieldCheck } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useRealtime } from "@/lib/realtime";

const TOOLS = [
  { href: "/integrations", title: "Connections", desc: "Connect Gmail OAuth & Telegram push alerts", icon: PlugZap },
  { href: "/discovery", title: "Find New Clients", desc: "Run custom city / country discovery batches", icon: Compass },
  { href: "/campaigns", title: "Follow-up Sequences", desc: "Edit automatic multi-day follow-up steps", icon: Rocket },
  { href: "/analytics", title: "Reports & Charts", desc: "See country, industry & conversion charts", icon: BarChart3 },
  { href: "/compliance", title: "Safety & Rules", desc: "Opt-out list, regional rules & audit history", icon: ShieldCheck },
  { href: "/notifications", title: "All Alerts", desc: "View every notification & past approval", icon: Bell },
];

export default function SetupAndToolsPage() {
  const { pushToast, refreshBadges } = useRealtime();
  const [biz, setBiz] = useState<any>(null);
  const [portfolioCount, setPortfolioCount] = useState(0);

  const load = () => {
    apiFetch("/settings/business").then(setBiz).catch(() => {});
    apiFetch<any[]>("/settings/portfolio").then((p) => setPortfolioCount(p.length)).catch(() => {});
  };
  useEffect(() => {
    load();
  }, []);

  const setMode = async (mode: "MOCK" | "SHADOW" | "LIVE") => {
    await apiFetch("/system/execution-mode", { method: "POST", body: JSON.stringify({ mode }) });
    pushToast(`Switched to ${mode === "LIVE" ? "Live Mode" : mode === "SHADOW" ? "Safe Test Mode" : "Demo Mode"}.`, "ok");
    refreshBadges();
    load();
  };

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    await apiFetch("/settings/business", {
      method: "PATCH",
      body: JSON.stringify({
        name: biz.name,
        default_price_usd: Number(biz.default_price_usd),
        physical_postal_address: biz.physical_postal_address,
        portfolio_base_url: biz.portfolio_base_url,
        booking_url: biz.booking_url,
        recontact_cooldown_days: Number(biz.recontact_cooldown_days),
      }),
    });
    pushToast("Saved your business settings.", "ok");
  };

  const syncPortfolio = async () => {
    const res = await apiFetch("/settings/portfolio/sync?live_fetch=true", { method: "POST" });
    pushToast(`Synced ${res.items_seen} portfolio edits (${res.created} new).`, "ok");
    load();
  };

  if (!biz) return <div className="py-16 text-center text-sm text-zinc-500">Loading setup...</div>;

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-white">Setup & Tools</h1>
        <p className="mt-1 text-sm text-zinc-400">Everything occasional lives calmly here — your daily work stays on Home & Quick Send.</p>
      </div>

      {/* Simple Mode Switcher */}
      <div className="rk-card flex flex-wrap items-center justify-between gap-4 p-5">
        <div>
          <div className="text-sm font-semibold text-white">Sending Mode</div>
          <div className="mt-0.5 text-xs text-zinc-400">Keep on <strong>Safe Test Mode</strong> until Gmail is connected and your address is filled in.</div>
        </div>
        <div className="flex gap-2">
          <button onClick={() => setMode("SHADOW")} className={biz.execution_mode === "SHADOW" ? "rk-btn-primary" : "rk-btn-secondary"}>Safe Test</button>
          <button onClick={() => setMode("LIVE")} className={biz.execution_mode === "LIVE" ? "rk-btn-primary" : "rk-btn-secondary"}>Live</button>
        </div>
      </div>

      {/* Clean Tool Grid */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {TOOLS.map(({ href, title, desc, icon: Icon }) => (
          <Link key={href} href={href} className="rk-card flex items-start gap-3.5 p-4 transition hover:border-[#323a4f]">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-[#191e29]">
              <Icon className="h-4 w-4 text-emerald-400" />
            </div>
            <div>
              <div className="text-sm font-semibold text-white">{title}</div>
              <div className="mt-0.5 text-xs text-zinc-400">{desc}</div>
            </div>
          </Link>
        ))}
      </div>

      {/* Compact Business Basics + Portfolio Sync */}
      <form onSubmit={save} className="rk-card space-y-4 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-white">Business Basics</h2>
            <p className="text-xs text-zinc-500">{portfolioCount} portfolio cuts synced from rk-media-works.vercel.app</p>
          </div>
          <button type="button" onClick={syncPortfolio} className="rk-btn-secondary inline-flex items-center gap-1.5 text-xs">
            <RefreshCw className="h-3.5 w-3.5" /> Sync Portfolio
          </button>
        </div>
        <div className="grid gap-3 md:grid-cols-2">
          <div>
            <label className="mb-1 block text-xs text-zinc-400">Standard Reel Price (USD)</label>
            <input type="number" value={biz.default_price_usd || 90} onChange={(e) => setBiz({ ...biz, default_price_usd: e.target.value })} className="rk-input w-full font-mono-num" />
          </div>
          <div>
            <label className="mb-1 block text-xs text-zinc-400">Cal.com Booking Link (optional)</label>
            <input value={biz.booking_url || ""} onChange={(e) => setBiz({ ...biz, booking_url: e.target.value })} placeholder="https://cal.com/rkmediaworks/15min" className="rk-input w-full" />
          </div>
          <div className="md:col-span-2">
            <label className="mb-1 block text-xs text-zinc-400">Business Mailing Address (required before Live Mode)</label>
            <input value={biz.physical_postal_address || ""} onChange={(e) => setBiz({ ...biz, physical_postal_address: e.target.value })} className="rk-input w-full" />
          </div>
        </div>
        <button type="submit" className="rk-btn-primary">Save Settings</button>
      </form>
    </div>
  );
}
