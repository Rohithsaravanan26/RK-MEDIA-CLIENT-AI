"use client";

import { useEffect, useState } from "react";
import { Compass } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { StatusBadge } from "@/components/StatusBadge";

const COUNTRIES = ["US", "UK", "CA", "AU", "AE", "DE"];
const INDUSTRIES = [
  "Event Production",
  "Wedding Production",
  "Corporate Event Agency",
  "AV & Live Events",
  "Experiential Marketing",
  "Event Design Studio",
  "Event Videography",
];

export default function DiscoveryPage() {
  const [jobs, setJobs] = useState<any[]>([]);
  const [country, setCountry] = useState("US");
  const [city, setCity] = useState("");
  const [industry, setIndustry] = useState("Event Production");
  const [provider, setProvider] = useState("youtube");
  const [maxResults, setMaxResults] = useState(15);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");

  const load = () => apiFetch<any[]>("/discovery/jobs").then(setJobs).catch(() => {});
  useEffect(() => {
    load();
  }, []);

  const runJob = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setMsg("");
    try {
      const res = await apiFetch("/discovery/jobs", {
        method: "POST",
        body: JSON.stringify({
          countries: [country],
          cities: city.trim() ? [city.trim()] : [],
          industries: [industry],
          provider,
          max_results: maxResults,
        }),
      });
      setMsg(`Done: ${res.items_found} found · ${res.items_created} new · ${res.items_deduped} deduped · ${res.items_already_reached} already reached ($0.00 cost).`);
      load();
    } catch (err: any) {
      setMsg(`Error: ${err.message}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-zinc-100">Lead Discovery</h1>
        <p className="mt-0.5 text-sm text-zinc-400">
          Live international discovery via YouTube Data API v3, Google Maps (Serper / Places API), and Google Search — automatically deduplicated against already-reached companies.
        </p>
      </div>

      <form onSubmit={runJob} className="rk-card grid gap-4 p-5 md:grid-cols-5">
        <div>
          <label className="mb-1 block text-xs text-zinc-400">Country</label>
          <select value={country} onChange={(e) => setCountry(e.target.value)} className="rk-input w-full">
            {COUNTRIES.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </div>
        <div>
          <label className="mb-1 block text-xs text-zinc-400">City (optional)</label>
          <input value={city} onChange={(e) => setCity(e.target.value)} placeholder="e.g. London, Austin" className="rk-input w-full" />
        </div>
        <div>
          <label className="mb-1 block text-xs text-zinc-400">Industry</label>
          <select value={industry} onChange={(e) => setIndustry(e.target.value)} className="rk-input w-full">
            {INDUSTRIES.map((ind) => <option key={ind} value={ind}>{ind}</option>)}
          </select>
        </div>
        <div>
          <label className="mb-1 block text-xs text-zinc-400">Source (Live APIs)</label>
          <select value={provider} onChange={(e) => setProvider(e.target.value)} className="rk-input w-full">
            <option value="youtube">YouTube Data API v3 (Live $0)</option>
            <option value="serper_maps">Google Maps — Serper (2,500 Free)</option>
            <option value="serper_search">Google Search — Serper (2,500 Free)</option>
            <option value="google_places">Google Places API (New)</option>
          </select>
        </div>
        <div className="flex items-end gap-2">
          <input type="number" min={1} max={100} value={maxResults} onChange={(e) => setMaxResults(Number(e.target.value))} className="rk-input w-20 font-mono-num" aria-label="Max results" />
          <button type="submit" disabled={busy} className="rk-btn-primary inline-flex flex-1 items-center justify-center gap-1.5 py-2">
            <Compass className="h-4 w-4" />
            {busy ? "Running..." : "Discover"}
          </button>
        </div>
      </form>

      {msg ? <div className="rounded-lg border border-emerald-500/25 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-200">{msg}</div> : null}

      <div className="rk-card overflow-hidden">
        <div className="border-b border-[#23262f] px-5 py-3 text-sm font-semibold text-zinc-200">Recent Discovery Jobs</div>
        <div tabIndex={0} role="region" aria-label="Discovery jobs table" className="rk-table-wrap">
          <table className="rk-table">
            <thead>
              <tr>
                <th>Provider</th>
                <th>Filters</th>
                <th>Status</th>
                <th>Found</th>
                <th>New</th>
                <th>Deduped</th>
                <th>Already Reached</th>
                <th>Cost</th>
              </tr>
            </thead>
            <tbody>
              {jobs.map((j) => (
                <tr key={j.id}>
                  <td className="font-mono-num text-zinc-200">{j.provider}</td>
                  <td>{(j.filters?.countries || []).join(", ")} · {(j.filters?.industries || []).join(", ") || "All"}</td>
                  <td><StatusBadge value={j.status} /></td>
                  <td className="font-mono-num">{j.items_found}</td>
                  <td className="font-mono-num text-emerald-300">{j.items_created}</td>
                  <td className="font-mono-num">{j.items_deduped}</td>
                  <td className="font-mono-num text-amber-300">{j.items_already_reached}</td>
                  <td className="font-mono-num">${(j.actual_cost_usd || 0).toFixed(2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
