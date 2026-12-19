"use client";

import { useEffect, useState } from "react";
import { Pause, Play, Plus } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { StatusBadge } from "@/components/StatusBadge";

export default function CampaignsPage() {
  const [campaigns, setCampaigns] = useState<any[]>([]);
  const [leads, setLeads] = useState<any[]>([]);
  const [name, setName] = useState("");
  const [country, setCountry] = useState("US");
  const [angle, setAngle] = useState("FAST_RETENTION_90");
  const [msg, setMsg] = useState("");

  const load = () => {
    apiFetch<any[]>("/campaigns").then(setCampaigns).catch(() => {});
    apiFetch<any[]>("/leads?outreach_status=NEVER_CONTACTED").then(setLeads).catch(() => {});
  };
  useEffect(() => {
    load();
  }, []);

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    await apiFetch("/campaigns", {
      method: "POST",
      body: JSON.stringify({ name, target_countries: [country], offer_angle: angle, channel: "EMAIL" }),
    });
    setName("");
    setMsg("Campaign created in DRAFT state.");
    load();
  };

  const enrollEligible = async (campId: string) => {
    const ids = leads.slice(0, 5).map((l) => l.id);
    if (!ids.length) {
      setMsg("No never-contacted leads available to enroll.");
      return;
    }
    const res = await apiFetch(`/campaigns/${campId}/enroll`, { method: "POST", body: JSON.stringify({ company_ids: ids }) });
    const okCount = (res.results || []).filter((r: any) => r.enrolled).length;
    setMsg(`Enrolled ${okCount}/${ids.length} lead(s) after compliance & anti-repeat checks.`);
    load();
  };

  const toggle = async (id: string, status: string) => {
    await apiFetch(`/campaigns/${id}/${status === "ACTIVE" ? "pause" : "activate"}`, { method: "POST" });
    load();
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-zinc-100">Campaign Manager</h1>
        <p className="mt-0.5 text-sm text-zinc-400">
          Multi-step follow-up sequences with timezone send windows, LIA compliance gates, and automatic cancellation on reply or opt-out.
        </p>
      </div>

      <form onSubmit={create} className="rk-card grid gap-3 p-5 md:grid-cols-4">
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Campaign name (e.g. UK Weddings Q1)" className="rk-input md:col-span-2" />
        <select value={country} onChange={(e) => setCountry(e.target.value)} className="rk-input">
          {["US", "UK", "CA", "AU", "AE", "EU"].map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
        <div className="flex gap-2">
          <select value={angle} onChange={(e) => setAngle(e.target.value)} className="rk-input flex-1">
            <option value="FAST_RETENTION_90">$90 Fast & Retention</option>
            <option value="FREE_HOOK_AUDIT">15s Free Hook Audit</option>
          </select>
          <button type="submit" className="rk-btn-primary inline-flex items-center gap-1"><Plus className="h-4 w-4" /> Create</button>
        </div>
      </form>

      {msg ? <div className="rounded-lg border border-emerald-500/25 bg-emerald-500/10 px-4 py-2 text-xs text-emerald-200">{msg}</div> : null}

      <div className="grid gap-4">
        {campaigns.map((c) => (
          <div key={c.id} className="rk-card p-5">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div className="flex items-center gap-2.5">
                  <h2 className="text-base font-semibold text-zinc-100">{c.name}</h2>
                  <StatusBadge value={c.status} />
                </div>
                <p className="mt-1 text-xs text-zinc-400">
                  Region: {c.target_countries.join(", ")} · Angle: {c.offer_angle} · Enrolled: <span className="font-mono-num text-zinc-200">{c.enrolled_count}</span> · Cap: {c.max_new_leads_per_day}/day
                </p>
              </div>
              <div className="flex gap-2">
                <button onClick={() => enrollEligible(c.id)} className="rk-btn-secondary">Enroll Eligible Leads</button>
                <button onClick={() => toggle(c.id, c.status)} className="rk-btn-primary inline-flex items-center gap-1.5">
                  {c.status === "ACTIVE" ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
                  {c.status === "ACTIVE" ? "Pause" : "Activate"}
                </button>
              </div>
            </div>
            <div className="mt-4 grid gap-2 md:grid-cols-3">
              {(c.steps || []).map((st: any) => (
                <div key={st.step_number} className="rounded-lg border border-[#23262f] bg-[#0e1015] p-3">
                  <div className="font-mono-num text-[11px] text-zinc-500">STEP {st.step_number} · +{st.delay_business_days}d</div>
                  <div className="mt-1 text-xs font-medium text-zinc-200">{st.objective.replaceAll("_", " ")}</div>
                  <div className="mt-0.5 text-[11px] text-zinc-500">{st.subject_hint}</div>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
