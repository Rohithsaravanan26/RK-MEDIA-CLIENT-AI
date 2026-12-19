"use client";

import { useEffect, useState } from "react";
import { Check, ExternalLink, Search, Sparkles, Upload, X } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useRealtime } from "@/lib/realtime";
import { StatusBadge } from "@/components/StatusBadge";

const FILTERS = [
  { key: "", label: "All" },
  { key: "NEVER_CONTACTED", label: "Ready" },
  { key: "ALREADY_REACHED", label: "Already Contacted" },
  { key: "IN_CONVERSATION", label: "Replied" },
  { key: "EXISTING_CLIENT", label: "Current Clients" },
];

export default function ClientsPage() {
  const { version, pushToast } = useRealtime();
  const [leads, setLeads] = useState<any[]>([]);
  const [filter, setFilter] = useState("");
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<any>(null);
  const [drafts, setDrafts] = useState<any[]>([]);

  const load = () => {
    const p = new URLSearchParams();
    if (filter) p.set("outreach_status", filter);
    if (search.trim()) p.set("q", search.trim());
    apiFetch<any[]>(`/leads?${p.toString()}`).then(setLeads).catch(() => {});
  };

  useEffect(() => {
    load();
  }, [filter, version]);

  useEffect(() => {
    if (typeof window !== "undefined") {
      const openId = new URLSearchParams(window.location.search).get("open");
      if (openId) openClient(openId);
    }
  }, []);

  const openClient = async (id: string) => {
    const [detail, allDrafts] = await Promise.all([
      apiFetch(`/leads/${id}`),
      apiFetch<any[]>("/drafts"),
    ]);
    setSelected(detail);
    setDrafts(allDrafts.filter((d) => d.company_id === id));
  };

  const markReached = async (id: string, status = "ALREADY_REACHED") => {
    await apiFetch(`/leads/${id}/mark-reached`, {
      method: "POST",
      body: JSON.stringify({ channel: "MANUAL_IMPORT", status, notes: "Locked from Clients drawer" }),
    });
    pushToast(`Marked as ${status === "EXISTING_CLIENT" ? "Current Client" : "Already Contacted"}.`, "ok");
    load();
    openClient(id);
  };

  const refreshResearch = async (id: string) => {
    const res = await apiFetch(`/leads/${id}/research`, { method: "POST" });
    pushToast(`Updated fit score: ${res.score.total_score}/100.`, "ok");
    load();
    openClient(id);
  };

  const onCsvUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    const res = await apiFetch("/leads/import-already-reached", { method: "POST", body: fd });
    pushToast(`Saved ${res.total_processed} past-contacted companies.`, "ok");
    load();
    e.target.value = "";
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">Clients</h1>
          <p className="mt-1 text-sm text-zinc-400">Click any company to see why they fit, their contact history, and ready messages.</p>
        </div>
        <label className="rk-btn-secondary inline-flex items-center gap-1.5 cursor-pointer">
          <Upload className="h-3.5 w-3.5" />
          Upload Already-Contacted CSV
          <input type="file" accept=".csv" onChange={onCsvUpload} className="hidden" />
        </label>
      </div>

      {/* Simple Pill Filters + Search */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1.5">
          {FILTERS.map((f) => (
            <button
              key={f.key || "all"}
              onClick={() => setFilter(f.key)}
              className={`rounded-full px-3.5 py-1.5 text-xs font-medium transition cursor-pointer ${
                filter === f.key ? "bg-zinc-100 text-zinc-950" : "bg-[#131720] text-zinc-400 hover:text-zinc-200 border border-[#232836]"
              }`}
            >
              {f.label}
            </button>
          ))}
        </div>
        <div className="relative">
          <Search className="absolute left-3 top-2.5 h-3.5 w-3.5 text-zinc-500" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && load()}
            placeholder="Search company..."
            className="rk-input w-56 pl-8"
          />
        </div>
      </div>

      {/* Clean Scannable List */}
      <div className="space-y-2">
        {leads.map((l) => (
          <button
            key={l.id}
            onClick={() => openClient(l.id)}
            className="rk-card flex w-full flex-wrap items-center justify-between gap-4 p-4 text-left transition hover:border-[#323a4f] cursor-pointer"
          >
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2.5">
                <span className="truncate text-sm font-semibold text-white">{l.display_name}</span>
                {l.latest_score >= 80 ? <span className="text-[11px] font-medium text-emerald-400">🔥 Hot Fit</span> : null}
              </div>
              <div className="mt-0.5 text-xs text-zinc-400">
                {l.primary_industry} · {l.city ? `${l.city}, ` : ""}{l.country_code}
              </div>
            </div>
            <div className="flex items-center gap-3">
              <span className="font-mono-num text-xs text-zinc-500">{l.latest_score}/100</span>
              <StatusBadge value={l.outreach_status} />
            </div>
          </button>
        ))}
        {leads.length === 0 ? <div className="rk-card py-12 text-center text-sm text-zinc-500">No companies match this filter.</div> : null}
      </div>

      {/* Unified Right-Side Slide-Over Client Drawer */}
      {selected ? (
        <div className="fixed inset-0 z-50 flex justify-end">
          <div className="fixed inset-0 bg-black/65 backdrop-blur-xs" onClick={() => setSelected(null)} />
          <div className="relative z-10 flex h-full w-full max-w-lg flex-col border-l border-[#232836] bg-[#0e1118] shadow-2xl">
            <div className="flex items-start justify-between border-b border-[#1f2430] p-5">
              <div>
                <h2 className="text-lg font-semibold text-white">{selected.display_name}</h2>
                <p className="text-xs text-zinc-400">{selected.primary_industry} · {selected.city || selected.country_code}</p>
              </div>
              <button onClick={() => setSelected(null)} className="rounded-lg p-1.5 text-zinc-400 hover:bg-zinc-800 cursor-pointer">
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="flex-1 space-y-5 overflow-y-auto p-5">
              {/* Block 1: Why They Fit */}
              <div className="rounded-xl border border-[#232836] bg-[#131720] p-4">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold uppercase tracking-wider text-zinc-400">Why They Fit</span>
                  <span className="font-mono-num text-sm font-semibold text-emerald-300">{selected.latest_score}/100</span>
                </div>
                <p className="mt-2 text-sm text-zinc-200">
                  {selected.video_profile?.video_opportunity_summary || "Good potential for consistent 48h short-form event reels."}
                </p>
                <div className="mt-2 text-xs text-zinc-400">
                  Suggested offer: <span className="text-zinc-200">{selected.video_profile?.recommended_package || "Fast & Retention ($90/edit)"}</span>
                </div>
                <button onClick={() => refreshResearch(selected.id)} className="rk-btn-secondary mt-3 inline-flex items-center gap-1.5 text-xs">
                  <Sparkles className="h-3.5 w-3.5" /> Refresh Info
                </button>
              </div>

              {/* Block 2: Contact Status & History */}
              <div className="rounded-xl border border-[#232836] bg-[#131720] p-4">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold uppercase tracking-wider text-zinc-400">Contact Status</span>
                  <StatusBadge value={selected.outreach_status} />
                </div>
                <div className="mt-2 space-y-1 text-xs text-zinc-300">
                  {selected.contacts?.[0]?.email_normalized ? <div>Email: {selected.contacts[0].email_normalized}</div> : null}
                  {selected.instagram_handle ? <div>Instagram: @{selected.instagram_handle}</div> : null}
                  {selected.phone_e164 ? <div>Phone/WA: {selected.phone_e164}</div> : null}
                </div>
                <div className="mt-3 flex flex-wrap gap-2">
                  {selected.outreach_status === "NEVER_CONTACTED" ? (
                    <button onClick={() => markReached(selected.id, "ALREADY_REACHED")} className="rk-btn-secondary inline-flex items-center gap-1 text-xs">
                      <Check className="h-3.5 w-3.5" /> Mark Already Contacted
                    </button>
                  ) : null}
                  {selected.outreach_status !== "EXISTING_CLIENT" ? (
                    <button onClick={() => markReached(selected.id, "EXISTING_CLIENT")} className="rk-btn-secondary text-xs">
                      Mark Current Client
                    </button>
                  ) : null}
                </div>
              </div>

              {/* Block 3: Ready Message */}
              {drafts[0] ? (
                <div className="rounded-xl border border-[#232836] bg-[#131720] p-4">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-semibold uppercase tracking-wider text-zinc-400">Ready Message</span>
                    <StatusBadge value={drafts[0].validation_status} />
                  </div>
                  <div className="mt-2 text-xs font-medium text-zinc-200">{drafts[0].subject}</div>
                  <pre className="mt-2 whitespace-pre-wrap font-sans text-xs leading-relaxed text-zinc-400">{drafts[0].body_text}</pre>
                  {drafts[0].matched_portfolio?.preview_url ? (
                    <a href={drafts[0].matched_portfolio.preview_url} target="_blank" rel="noreferrer" className="mt-3 inline-flex items-center gap-1 text-xs text-emerald-400 hover:underline">
                      Matched reel: {drafts[0].matched_portfolio.title} <ExternalLink className="h-3 w-3" />
                    </a>
                  ) : null}
                </div>
              ) : null}
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
