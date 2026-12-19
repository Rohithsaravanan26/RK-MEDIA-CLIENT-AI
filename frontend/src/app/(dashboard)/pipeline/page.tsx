"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";

const STAGES = ["DISCOVERED", "QUALIFIED", "CONTACTED", "INTERESTED", "MEETING_BOOKED", "PROPOSAL_SENT", "WON", "LOST"];

export default function PipelinePage() {
  const [deals, setDeals] = useState<any[]>([]);

  const load = () => apiFetch<any[]>("/pipeline/deals").then(setDeals).catch(() => {});
  useEffect(() => {
    load();
  }, []);

  const moveStage = async (dealId: string, stage: string) => {
    await apiFetch(`/pipeline/deals/${dealId}/stage`, { method: "PATCH", body: JSON.stringify({ stage, reason: "Kanban move" }) });
    load();
  };

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold text-zinc-100">CRM Pipeline</h1>
        <p className="mt-0.5 text-sm text-zinc-400">Move prospects from discovery through meeting, proposal, and closed deals ($90/reel · $375 5-Pack · $690 10-Pack · $1,199/mo).</p>
      </div>

      <div className="flex gap-3 overflow-x-auto pb-3">
        {STAGES.map((stage) => {
          const col = deals.filter((d) => d.stage === stage);
          const colVal = col.reduce((sum, d) => sum + (d.estimated_monthly_value_usd || 0), 0);
          return (
            <div key={stage} className="rk-card w-64 shrink-0 p-3">
              <div className="mb-3 flex items-center justify-between border-b border-[#23262f] pb-2">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-300">{stage.replaceAll("_", " ")}</span>
                <span className="font-mono-num text-[11px] text-zinc-500">{col.length} · ${Math.round(colVal)}</span>
              </div>
              <div className="space-y-2">
                {col.map((d) => (
                  <div key={d.id} className="rounded-lg border border-[#23262f] bg-[#0e1015] p-3">
                    <div className="text-xs font-semibold text-zinc-100">{d.company_name}</div>
                    <div className="mt-0.5 text-[11px] text-zinc-500">{d.package_name}</div>
                    <div className="font-mono-num mt-1.5 text-xs font-medium text-emerald-300">${Math.round(d.estimated_monthly_value_usd)}</div>
                    <select
                      value={d.stage}
                      onChange={(e) => moveStage(d.id, e.target.value)}
                      className="rk-input mt-2 w-full py-1 text-[11px]"
                      aria-label={`Move stage for ${d.company_name}`}
                    >
                      {STAGES.map((s) => <option key={s} value={s}>{s.replaceAll("_", " ")}</option>)}
                    </select>
                  </div>
                ))}
                {col.length === 0 ? <div className="py-4 text-center text-[11px] text-zinc-600">Empty</div> : null}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
