"use client";

import { useEffect, useState } from "react";
import { ExternalLink } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { StatusBadge } from "@/components/StatusBadge";

export default function ResearchPage() {
  const [rows, setRows] = useState<any[]>([]);
  useEffect(() => {
    apiFetch<any[]>("/research").then(setRows).catch(() => {});
  }, []);

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold text-zinc-100">AI Research & Video Gap Signals</h1>
        <p className="mt-0.5 text-sm text-zinc-400">
          Every fact is citation-locked to a public source URL & verbatim snippet. No invented claims are allowed into outreach drafts.
        </p>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        {rows.map((r) => (
          <div key={r.company_id} className="rk-card p-5">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h2 className="text-sm font-semibold text-zinc-100">{r.display_name}</h2>
                <p className="text-xs text-zinc-500">{r.primary_industry} · {r.city ? `${r.city}, ` : ""}{r.country_code}</p>
              </div>
              <div className="flex items-center gap-2">
                <span className="font-mono-num text-sm font-semibold text-zinc-200">{r.latest_score}</span>
                <StatusBadge value={r.outreach_status} />
              </div>
            </div>

            {r.video_profile ? (
              <div className="mt-3 rounded-lg border border-violet-500/20 bg-violet-500/8 p-3 text-xs">
                <div className="font-medium text-violet-200">Video Opportunity · {r.video_profile.recommended_package}</div>
                <p className="mt-1 text-zinc-300">{r.video_profile.video_opportunity_summary}</p>
                <div className="font-mono-num mt-2 flex flex-wrap gap-3 text-[11px] text-zinc-400">
                  <span>Videos: {r.video_profile.total_videos}</span>
                  <span>Long 90d: {r.video_profile.long_form_last_90d}</span>
                  <span>Shorts 90d: {r.video_profile.shorts_last_90d}</span>
                  <span>Gap: {r.video_profile.avg_upload_gap_days ?? "—"}d</span>
                </div>
              </div>
            ) : null}

            <div className="mt-3 space-y-2">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-zinc-500">Cited Evidence Facts ({r.facts?.length || 0})</div>
              {(r.facts || []).map((f: any) => (
                <div key={f.id} className="rounded-lg border border-[#1f232d] bg-[#0e1015] p-2.5 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-zinc-200">{f.claim_text}</span>
                    <a href={f.source_url} target="_blank" rel="noreferrer" className="shrink-0 text-emerald-400 hover:underline">
                      <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                  </div>
                  {f.verbatim_snippet ? <div className="mt-1 text-[11px] italic text-zinc-500">"{f.verbatim_snippet}"</div> : null}
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
