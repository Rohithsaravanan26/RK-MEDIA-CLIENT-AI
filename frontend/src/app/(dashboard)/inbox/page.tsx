"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { useRealtime } from "@/lib/realtime";
import { StatusBadge } from "@/components/StatusBadge";

const STAGES = [
  { key: "DISCOVERED", label: "New" },
  { key: "QUALIFIED", label: "Good Fit" },
  { key: "CONTACTED", label: "Contacted" },
  { key: "INTERESTED", label: "Interested" },
  { key: "MEETING_BOOKED", label: "Call Booked" },
  { key: "PROPOSAL_SENT", label: "Quote Sent" },
  { key: "WON", label: "Won" },
  { key: "LOST", label: "Lost" },
];

export default function RepliesAndDealsPage() {
  const { version, pushToast } = useRealtime();
  const [view, setView] = useState<"replies" | "deals">("replies");
  const [threads, setThreads] = useState<any[]>([]);
  const [deals, setDeals] = useState<any[]>([]);
  const [leads, setLeads] = useState<any[]>([]);
  const [selected, setSelected] = useState<any>(null);
  const [replyText, setReplyText] = useState("");
  const [showSim, setShowSim] = useState(false);
  const [simCompany, setSimCompany] = useState("");
  const [simBody, setSimBody] = useState("Interested! Can you share pricing for a 5-pack?");

  const load = () => {
    apiFetch<any[]>("/inbox/threads").then(setThreads).catch(() => {});
    apiFetch<any[]>("/pipeline/deals").then(setDeals).catch(() => {});
    apiFetch<any[]>("/leads").then((rows) => {
      setLeads(rows);
      if (!simCompany && rows.length) setSimCompany(rows[0].id);
    }).catch(() => {});
  };

  useEffect(() => {
    load();
  }, [version]);

  const openThread = async (id: string) => {
    const detail = await apiFetch(`/inbox/threads/${id}`);
    setSelected(detail);
    setReplyText(detail.suggested_reply || "");
  };

  const sendReply = async () => {
    if (!selected || !replyText.trim()) return;
    await apiFetch(`/inbox/threads/${selected.id}/reply`, { method: "POST", body: JSON.stringify({ body_text: replyText }) });
    pushToast("Reply sent!", "ok");
    openThread(selected.id);
    load();
  };

  const moveStage = async (dealId: string, stage: string) => {
    setDeals((prev) => prev.map((d) => (d.id === dealId ? { ...d, stage } : d)));
    await apiFetch(`/pipeline/deals/${dealId}/stage`, { method: "PATCH", body: JSON.stringify({ stage, reason: "Updated from Replies & Deals" }) });
    pushToast("Deal updated.", "ok");
  };

  const simulate = async (e: React.FormEvent) => {
    e.preventDefault();
    const target = leads.find((l) => l.id === simCompany);
    const email = target?.contacts?.[0]?.email_normalized || "prospect@example.com";
    const res = await apiFetch("/inbox/simulate-reply", {
      method: "POST",
      body: JSON.stringify({ company_id: simCompany, from_email: email, subject: "Re: reels", body_text: simBody }),
    });
    setShowSim(false);
    load();
    openThread(res.thread_id);
  };

  const syncInbox = async () => {
    try {
      const res = await apiFetch<{ checked: number; new_lead_replies: number }>("/integrations/gmail/sync-replies", { method: "POST" });
      pushToast(`Checked ${res.checked} emails · ${res.new_lead_replies} new replies.`, "ok");
      load();
    } catch (e: any) {
      pushToast(e.message, "warn");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">Replies & Deals</h1>
          <p className="mt-1 text-sm text-zinc-400">See who replied, send quick answers, and track every deal value.</p>
        </div>
        <div className="flex items-center gap-2">
          <div className="flex rounded-full border border-[#232836] bg-[#131720] p-1">
            <button onClick={() => setView("replies")} className={`rounded-full px-4 py-1.5 text-xs font-medium cursor-pointer ${view === "replies" ? "bg-zinc-100 text-zinc-950" : "text-zinc-400"}`}>
              Replies ({threads.length})
            </button>
            <button onClick={() => setView("deals")} className={`rounded-full px-4 py-1.5 text-xs font-medium cursor-pointer ${view === "deals" ? "bg-zinc-100 text-zinc-950" : "text-zinc-400"}`}>
              Deals ({deals.length})
            </button>
          </div>
          {view === "replies" ? (
            <button onClick={syncInbox} className="rk-btn-secondary text-xs">
              Sync Gmail
            </button>
          ) : null}
        </div>
      </div>

      {showSim && view === "replies" ? (
        <form onSubmit={simulate} className="rk-card grid gap-2.5 p-4 md:grid-cols-4">
          <select value={simCompany} onChange={(e) => setSimCompany(e.target.value)} className="rk-input">
            {leads.map((l) => <option key={l.id} value={l.id}>{l.display_name}</option>)}
          </select>
          <input value={simBody} onChange={(e) => setSimBody(e.target.value)} className="rk-input md:col-span-2" placeholder="Sample reply message..." />
          <button type="submit" className="rk-btn-primary">Run Test</button>
        </form>
      ) : null}

      {view === "replies" ? (
        <div className="grid gap-4 lg:grid-cols-3">
          <div className="rk-card space-y-2 p-3">
            {threads.length === 0 ? <div className="p-6 text-center text-xs text-zinc-500">No replies yet.</div> : null}
            {threads.map((t) => (
              <button
                key={t.id}
                onClick={() => openThread(t.id)}
                className={`w-full rounded-xl border p-3.5 text-left transition cursor-pointer ${
                  selected?.id === t.id ? "border-emerald-500/40 bg-[#171e26]" : "border-[#1f2430] bg-[#0e1118] hover:border-[#2e3547]"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate text-sm font-medium text-white">{t.company_name}</span>
                  <StatusBadge value={t.latest_classification} />
                </div>
                <div className="mt-1 truncate text-xs text-zinc-500">{t.subject}</div>
              </button>
            ))}
          </div>

          <div className="rk-card p-5 lg:col-span-2">
            {!selected ? (
              <div className="py-16 text-center text-sm text-zinc-500">Pick a reply on the left to read and answer.</div>
            ) : (
              <div className="space-y-4">
                <div className="flex items-center justify-between border-b border-[#1f2430] pb-3">
                  <div>
                    <h2 className="text-base font-semibold text-white">{selected.company_name}</h2>
                    <div className="text-xs text-zinc-500">{selected.subject}</div>
                  </div>
                  <StatusBadge value={selected.latest_classification} />
                </div>
                <div className="max-h-72 space-y-2.5 overflow-y-auto">
                  {(selected.messages || []).map((m: any) => (
                    <div key={m.id} className={`rounded-xl border p-3.5 text-xs ${m.direction === "INBOUND" ? "border-[#2a3040] bg-[#141923]" : "border-emerald-500/20 bg-emerald-500/8"}`}>
                      <div className="mb-1 text-[10px] font-medium uppercase tracking-wider text-zinc-500">{m.direction === "INBOUND" ? "Them" : "You"}</div>
                      <div className="whitespace-pre-wrap text-zinc-200">{m.body_text}</div>
                    </div>
                  ))}
                </div>
                <div className="space-y-2 border-t border-[#1f2430] pt-3">
                  <textarea value={replyText} onChange={(e) => setReplyText(e.target.value)} rows={3} className="rk-input w-full" placeholder="Write your reply..." />
                  <button onClick={sendReply} className="rk-btn-primary">Send Reply</button>
                </div>
              </div>
            )}
          </div>
        </div>
      ) : (
        <div className="space-y-2.5">
          {deals.map((d) => (
            <div key={d.id} className="rk-card flex flex-wrap items-center justify-between gap-4 p-4">
              <div>
                <div className="text-sm font-semibold text-white">{d.company_name}</div>
                <div className="text-xs text-zinc-400">{d.package_name}</div>
              </div>
              <div className="flex items-center gap-3">
                <span className="font-mono-num text-sm font-semibold text-emerald-300">${Math.round(d.estimated_monthly_value_usd)}</span>
                <select value={d.stage} onChange={(e) => moveStage(d.id, e.target.value)} className="rk-input py-1.5 text-xs">
                  {STAGES.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
                </select>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
