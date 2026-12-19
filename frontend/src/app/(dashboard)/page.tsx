"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, CheckCircle2, Mail, MessageCircle, Play, Send, Sparkles } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useRealtime } from "@/lib/realtime";

export default function HomePage() {
  const { version, pushToast, autopilotStep } = useRealtime();
  const [data, setData] = useState<any>(null);
  const [running, setRunning] = useState(false);

  const load = () => apiFetch("/dashboard/today").then(setData).catch(() => {});
  useEffect(() => {
    load();
  }, [version]);

  const runAutopilot = async () => {
    setRunning(true);
    try {
      const res = await apiFetch("/autopilot/run", {
        method: "POST",
        body: JSON.stringify({ max_leads: 10, countries: ["US", "UK", "CA", "AU", "AE"], industries: ["Event Production", "Wedding Production"] }),
      });
      pushToast(res.summary, "ok");
      load();
    } catch (e: any) {
      pushToast(e.message || "Could not run Autopilot.", "warn");
    } finally {
      setRunning(false);
    }
  };

  if (!data) {
    return <div className="py-16 text-center text-sm text-zinc-500">Loading your daily summary...</div>;
  }

  const m = data.metrics || {};
  const hour = new Date().getHours();
  const greeting = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";

  const iconFor = (kind: string) => {
    if (kind === "REPLY") return <MessageCircle className="h-5 w-5 text-emerald-400" />;
    if (kind === "EMAIL_BATCH") return <Mail className="h-5 w-5 text-amber-400" />;
    if (kind === "QUICK_SEND") return <Send className="h-5 w-5 text-sky-400" />;
    return <Sparkles className="h-5 w-5 text-zinc-300" />;
  };

  return (
    <div className="space-y-8">
      {/* Calm Autopilot Hero */}
      <section className="flex flex-wrap items-center justify-between gap-5">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">
            {greeting}, {data.owner_name}
          </h1>
          <p className="mt-1.5 text-sm text-zinc-400">{data.summary_line}</p>
        </div>
        <button
          onClick={runAutopilot}
          disabled={running || data.global_paused}
          className="inline-flex items-center gap-2 rounded-xl bg-emerald-500 px-5 py-3 text-sm font-semibold text-zinc-950 transition hover:bg-emerald-400 disabled:opacity-45 cursor-pointer"
        >
          <Play className="h-4 w-4 fill-current" />
          {running ? "Running Autopilot..." : "Run Autopilot Now"}
        </button>
      </section>

      {autopilotStep ? (
        <div className="flex items-center gap-2.5 rounded-xl border border-emerald-500/25 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-200">
          <Sparkles className="h-4 w-4 shrink-0 animate-pulse" />
          <span>{autopilotStep.message}</span>
        </div>
      ) : null}

      {/* 4 Calm Key Numbers */}
      <section className="grid grid-cols-2 gap-3.5 md:grid-cols-4">
        <div className="rk-card p-5">
          <div className="text-xs font-medium text-zinc-400">Hot Leads</div>
          <div className="font-mono-num mt-2 text-3xl font-semibold text-white">{m.hot_leads || 0}</div>
        </div>
        <div className="rk-card p-5">
          <div className="text-xs font-medium text-zinc-400">Already Contacted</div>
          <div className="font-mono-num mt-2 text-3xl font-semibold text-white">{m.reached || 0}</div>
        </div>
        <div className="rk-card p-5">
          <div className="text-xs font-medium text-zinc-400">Hot Replies</div>
          <div className="font-mono-num mt-2 text-3xl font-semibold text-emerald-300">{m.hot_replies || 0}</div>
        </div>
        <div className="rk-card p-5">
          <div className="text-xs font-medium text-zinc-400">Est. Pipeline</div>
          <div className="font-mono-num mt-2 text-3xl font-semibold text-white">${(m.pipeline_value_usd || 0).toLocaleString()}</div>
        </div>
      </section>

      {/* Only What Needs You Today */}
      <section className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-zinc-400">
            Needs You Today ({(data.needs_you_today || []).length})
          </h2>
          <span className="text-xs text-zinc-500">Everything else runs automatically</span>
        </div>

        <div className="space-y-2.5">
          {(data.needs_you_today || []).map((task: any) => (
            <div key={task.id} className="rk-card flex flex-wrap items-center justify-between gap-4 p-5 transition hover:border-[#2e3547]">
              <div className="flex items-start gap-3.5">
                <div className="mt-0.5 flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#191e29]">
                  {iconFor(task.kind)}
                </div>
                <div>
                  <div className="text-sm font-semibold text-zinc-100">{task.title}</div>
                  <div className="mt-0.5 text-xs text-zinc-400">{task.subtitle}</div>
                </div>
              </div>
              {task.href === "#autopilot" ? (
                <button onClick={runAutopilot} disabled={running} className="rk-btn-primary inline-flex items-center gap-1.5 px-4 py-2">
                  {task.cta} <ArrowRight className="h-3.5 w-3.5" />
                </button>
              ) : (
                <Link href={task.href} className="rk-btn-primary inline-flex items-center gap-1.5 px-4 py-2">
                  {task.cta} <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              )}
            </div>
          ))}
        </div>
      </section>

      {/* Calm Reassurance List */}
      <section className="rounded-xl border border-[#1d222e] bg-[#0e1118] p-5">
        <div className="mb-3 text-xs font-semibold uppercase tracking-wider text-zinc-500">Already Handled For You</div>
        <ul className="space-y-2 text-sm text-zinc-400">
          {(data.auto_completed || []).map((line: string, i: number) => (
            <li key={i} className="flex items-start gap-2.5">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-500/80" />
              <span>{line}</span>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
