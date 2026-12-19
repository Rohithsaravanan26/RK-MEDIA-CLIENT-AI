"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, Check, CheckCheck, Copy, ExternalLink, RefreshCw, Send, SkipForward } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useRealtime } from "@/lib/realtime";
import { StatusBadge } from "@/components/StatusBadge";

export default function QuickSendPage() {
  const { version, badges, pushToast, refreshBadges } = useRealtime();
  const [tab, setTab] = useState<"social" | "emails">("social");
  const [queue, setQueue] = useState<any[]>([]);
  const [drafts, setDrafts] = useState<any[]>([]);
  const [busyBatch, setBusyBatch] = useState(false);

  const load = () => {
    apiFetch<any[]>("/assisted-queue").then(setQueue).catch(() => {});
    apiFetch<any[]>("/drafts").then(setDrafts).catch(() => {});
  };

  useEffect(() => {
    if (typeof window !== "undefined") {
      const p = new URLSearchParams(window.location.search).get("tab");
      if (p === "emails") setTab("emails");
    }
  }, []);

  useEffect(() => {
    load();
  }, [version]);

  const pendingSocial = queue.filter((q) => q.status === "PENDING");
  const doneSocial = queue.length - pendingSocial.length;
  const activeCard = pendingSocial[0] || null;
  const progressPct = queue.length ? Math.round((doneSocial / queue.length) * 100) : 100;

  const markSocial = async (item: any, outcome: "SENT_CONFIRMED" | "SKIPPED") => {
    // Optimistic instant update for effortless rapid-fire UX!
    setQueue((prev) => prev.map((q) => (q.id === item.id ? { ...q, status: outcome } : q)));
    if (outcome === "SENT_CONFIRMED") {
      navigator.clipboard?.writeText(item.draft_text).catch(() => {});
    }
    try {
      await apiFetch(`/assisted-queue/${item.id}/complete?outcome=${outcome}`, { method: "POST" });
      pushToast(outcome === "SENT_CONFIRMED" ? `${item.company_name} marked Already Contacted.` : `Skipped ${item.company_name}.`, "ok");
      refreshBadges();
    } catch {
      load();
    }
  };

  const approveAllSafe = async () => {
    setBusyBatch(true);
    try {
      const res = await apiFetch("/drafts/approve-safe-batch?send_now=true", { method: "POST" });
      pushToast(res.summary, "ok");
      load();
    } catch (e: any) {
      pushToast(e.message, "warn");
    } finally {
      setBusyBatch(false);
    }
  };

  const approveOne = async (id: string) => {
    try {
      setDrafts((prev) => prev.map((d) => (d.id === id ? { ...d, validation_status: "SENT" } : d)));
      const res = await apiFetch(`/drafts/${id}/approve?send_now=true`, { method: "POST" });
      pushToast(res.message || "Approved & queued.", "ok");
      refreshBadges();
    } catch (e: any) {
      pushToast(e.message, "warn");
      load();
    }
  };

  const regenerateOne = async (id: string) => {
    try {
      await apiFetch(`/drafts/${id}/regenerate`, { method: "POST" });
      pushToast("Rewritten in your RK Media Works collaboration voice!", "ok");
      load();
    } catch (e: any) {
      pushToast(e.message, "warn");
    }
  };

  const readyEmails = drafts.filter((d) => !["SENT", "REJECTED"].includes(d.validation_status));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">Quick Send</h1>
          <p className="mt-1 text-sm text-zinc-400">Everything is already written for you — finish today's outreach in ~2 minutes.</p>
        </div>
        <div className="flex rounded-full border border-[#232836] bg-[#131720] p-1">
          <button onClick={() => setTab("social")} className={`rounded-full px-4 py-1.5 text-xs font-medium cursor-pointer ${tab === "social" ? "bg-zinc-100 text-zinc-950" : "text-zinc-400"}`}>
            IG & WhatsApp ({pendingSocial.length})
          </button>
          <button onClick={() => setTab("emails")} className={`rounded-full px-4 py-1.5 text-xs font-medium cursor-pointer ${tab === "emails" ? "bg-zinc-100 text-zinc-950" : "text-zinc-400"}`}>
            Emails ({readyEmails.length})
          </button>
        </div>
      </div>

      {tab === "social" ? (
        <div className="space-y-4">
          <div className="space-y-1.5">
            <div className="flex justify-between text-xs text-zinc-400">
              <span>Today's progress</span>
              <span className="font-mono-num">{doneSocial} of {queue.length} done</span>
            </div>
            <div className="h-2 w-full overflow-hidden rounded-full bg-[#1a1f2b]">
              <div className="h-full rounded-full bg-emerald-500 transition-all" style={{ width: `${progressPct}%` }} />
            </div>
          </div>

          {activeCard ? (
            <div className="rk-card mx-auto max-w-2xl p-6">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="text-xs font-medium uppercase tracking-wider text-zinc-500">
                    Next up · {activeCard.channel.includes("WHATSAPP") ? "WhatsApp" : activeCard.channel === "CONTACT_ENRICH" ? "YouTube Channel Contact" : "Instagram DM"}
                  </div>
                  <h2 className="mt-1 text-xl font-semibold text-white">{activeCard.company_name}</h2>
                </div>
                <span className="rounded-full bg-emerald-500/10 px-3 py-1 font-mono-num text-xs font-semibold text-emerald-300">
                  {activeCard.priority_score}/100 fit
                </span>
              </div>

              <p className="mt-4 rounded-xl border border-[#232836] bg-[#0b0d12] p-4 text-sm leading-relaxed text-zinc-200">
                {activeCard.draft_text}
              </p>

              <div className="mt-5 flex flex-wrap gap-2.5">
                {activeCard.action_url ? (
                  <a
                    href={activeCard.action_url}
                    target="_blank"
                    rel="noreferrer"
                    onClick={() => navigator.clipboard?.writeText(activeCard.draft_text).catch(() => {})}
                    className="rk-btn-primary inline-flex flex-1 items-center justify-center gap-2 py-3 text-sm"
                  >
                    <ExternalLink className="h-4 w-4" />
                    1. Copy & Open {activeCard.channel.includes("WHATSAPP") ? "WhatsApp" : activeCard.channel === "CONTACT_ENRICH" ? "YouTube About" : "Instagram"}
                  </a>
                ) : null}
                <button
                  onClick={() => markSocial(activeCard, "SENT_CONFIRMED")}
                  className="inline-flex flex-1 items-center justify-center gap-2 rounded-xl bg-emerald-500 px-5 py-3 text-sm font-semibold text-zinc-950 hover:bg-emerald-400 cursor-pointer"
                >
                  <Check className="h-4 w-4" />
                  2. Done, Next
                </button>
              </div>

              <div className="mt-3 flex justify-between text-xs text-zinc-500">
                <button onClick={() => { navigator.clipboard?.writeText(activeCard.draft_text).catch(() => {}); pushToast("Copied message text.", "info"); }} className="inline-flex items-center gap-1 hover:text-zinc-300 cursor-pointer">
                  <Copy className="h-3.5 w-3.5" /> Copy text again
                </button>
                <button onClick={() => markSocial(activeCard, "SKIPPED")} className="inline-flex items-center gap-1 hover:text-zinc-300 cursor-pointer">
                  <SkipForward className="h-3.5 w-3.5" /> Skip this one
                </button>
              </div>
            </div>
          ) : (
            <div className="rk-card space-y-3 py-14 text-center">
              <div className="text-lg font-semibold text-white">All caught up!</div>
              <p className="text-sm text-zinc-400">You finished every Instagram & WhatsApp message for today.</p>
              <div className="flex justify-center gap-2 pt-2">
                {readyEmails.length > 0 ? (
                  <button onClick={() => setTab("emails")} className="rk-btn-primary inline-flex items-center gap-1.5">
                    Continue to Emails ({readyEmails.length}) <ArrowRight className="h-3.5 w-3.5" />
                  </button>
                ) : badges.replies > 0 ? (
                  <Link href="/inbox" className="rk-btn-primary inline-flex items-center gap-1.5">
                    Check Hot Replies ({badges.replies}) <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                ) : (
                  <Link href="/" className="rk-btn-secondary inline-flex items-center gap-1.5">
                    Back to Home <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                )}
              </div>
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-4">
          <div className="rk-card flex flex-wrap items-center justify-between gap-3 p-4">
            <div className="text-sm text-zinc-300">
              Approve every safe, fact-checked email in 1 click (strict regions stay separated for review).
            </div>
            <button onClick={approveAllSafe} disabled={busyBatch || readyEmails.length === 0} className="inline-flex items-center gap-2 rounded-xl bg-emerald-500 px-4 py-2 text-sm font-semibold text-zinc-950 hover:bg-emerald-400 disabled:opacity-40 cursor-pointer">
              <CheckCheck className="h-4 w-4" />
              {busyBatch ? "Sending..." : "Approve All Safe"}
            </button>
          </div>

          <div className="space-y-3">
            {readyEmails.map((d) => (
              <div key={d.id} className="rk-card p-5">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-semibold text-white">{d.company_name}</span>
                      <StatusBadge value={d.validation_status} />
                    </div>
                    <div className="mt-0.5 text-xs text-zinc-400">{d.subject}</div>
                  </div>
                  <div className="flex gap-2">
                    <button onClick={() => regenerateOne(d.id)} className="rk-btn-secondary inline-flex items-center gap-1.5 text-xs">
                      <RefreshCw className="h-3.5 w-3.5" /> Rewrite
                    </button>
                    <button onClick={() => approveOne(d.id)} className="rk-btn-primary inline-flex items-center gap-1.5">
                      <Send className="h-3.5 w-3.5" /> Approve & Send
                    </button>
                  </div>
                </div>
                <pre className="mt-3 whitespace-pre-wrap rounded-xl bg-[#0b0d12] p-3.5 font-sans text-xs leading-relaxed text-zinc-300">{d.body_text}</pre>
              </div>
            ))}
            {readyEmails.length === 0 ? <div className="rk-card py-12 text-center text-sm text-zinc-400">No emails waiting — run Autopilot from Home to prepare more.</div> : null}
          </div>
        </div>
      )}
    </div>
  );
}
