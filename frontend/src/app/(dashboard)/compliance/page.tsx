"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { StatusBadge } from "@/components/StatusBadge";

export default function CompliancePage() {
  const [policies, setPolicies] = useState<any[]>([]);
  const [suppressions, setSuppressions] = useState<any[]>([]);
  const [audit, setAudit] = useState<any>(null);
  const [supVal, setSupVal] = useState("");
  const [supScope, setSupScope] = useState("EMAIL_HASH");
  const [msg, setMsg] = useState("");

  const load = () => {
    apiFetch<any[]>("/compliance/policies").then(setPolicies).catch(() => {});
    apiFetch<any[]>("/compliance/suppressions").then(setSuppressions).catch(() => {});
    apiFetch("/compliance/audit-logs").then(setAudit).catch(() => {});
  };
  useEffect(() => {
    load();
  }, []);

  const addSup = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!supVal.trim()) return;
    await apiFetch("/compliance/suppressions", { method: "POST", body: JSON.stringify({ scope: supScope, value: supVal.trim(), reason: "MANUAL_DNC" }) });
    setSupVal("");
    setMsg("Added permanent salted SHA-256 suppression hash.");
    load();
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-zinc-100">Compliance Centre</h1>
        <p className="mt-0.5 text-sm text-zinc-400">
          Country-aware YAML policy packs (US, CA, UK, EU, AU, UAE), permanent SHA-256 suppression list & immutable hash-chained audit trail.
        </p>
      </div>

      <div className="grid gap-3 md:grid-cols-3">
        {policies.map((p) => (
          <div key={p.country_code} className="rk-card p-4">
            <div className="flex items-center justify-between gap-2">
              <span className="font-mono-num text-sm font-semibold text-zinc-100">{p.country_code} · {p.regime}</span>
              <StatusBadge value={p.strict_owner_review ? "OWNER_REVIEW" : "ALLOW"} />
            </div>
            <p className="mt-2 text-xs text-zinc-400">{p.notes}</p>
            <div className="mt-2 text-[11px] text-zinc-500">LIA required: {p.require_lia ? "Yes" : "No"} · Unsubscribe: Instant</div>
          </div>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <div className="rk-card p-5">
          <h2 className="mb-3 text-sm font-semibold text-zinc-200">Permanent Suppression List ({suppressions.length})</h2>
          <form onSubmit={addSup} className="mb-3 flex gap-2">
            <select value={supScope} onChange={(e) => setSupScope(e.target.value)} className="rk-input">
              <option value="EMAIL_HASH">Email</option>
              <option value="DOMAIN">Domain</option>
              <option value="PHONE_HASH">Phone</option>
            </select>
            <input value={supVal} onChange={(e) => setSupVal(e.target.value)} placeholder="email@domain.com" className="rk-input flex-1" />
            <button type="submit" className="rk-btn-primary">Suppress</button>
          </form>
          {msg ? <div className="mb-2 text-xs text-emerald-300">{msg}</div> : null}
          <div className="max-h-60 space-y-1.5 overflow-y-auto">
            {suppressions.map((s) => (
              <div key={s.id} className="flex items-center justify-between rounded-lg border border-[#1f232d] bg-[#0e1015] px-3 py-2 text-xs">
                <span className="font-mono-num text-zinc-300">{s.display_hint} · {s.hash_prefix}…</span>
                <StatusBadge value={s.reason} />
              </div>
            ))}
            {suppressions.length === 0 ? <div className="py-6 text-center text-xs text-zinc-500">No suppressions recorded yet.</div> : null}
          </div>
        </div>

        <div className="rk-card p-5">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-zinc-200">Immutable Audit Chain</h2>
            {audit ? <StatusBadge value={audit.chain_valid ? "VALID" : "CRITICAL"} /> : null}
          </div>
          <div className="max-h-72 space-y-1.5 overflow-y-auto">
            {(audit?.logs || []).map((l: any) => (
              <div key={l.seq} className="rounded-lg border border-[#1f232d] bg-[#0e1015] px-3 py-2 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono-num text-zinc-200">#{l.seq} · {l.action}</span>
                  <span className="font-mono-num text-[10px] text-zinc-500">{l.entry_hash_prefix}…</span>
                </div>
                <div className="text-[11px] text-zinc-500">{l.actor_type} · {l.policy_decision}</div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
