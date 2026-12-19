"use client";

import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { apiFetch } from "@/lib/api";

const COLORS = ["#10b981", "#8b5cf6", "#f59e0b", "#0ea5e9", "#f43f5e", "#71717a"];

export default function AnalyticsPage() {
  const [data, setData] = useState<any>(null);
  useEffect(() => {
    apiFetch("/analytics/summary").then(setData).catch(() => {});
  }, []);

  if (!data) return <div className="py-12 text-sm text-zinc-500">Loading analytics...</div>;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-zinc-100">Sales & Channel Analytics</h1>
        <p className="mt-0.5 text-sm text-zinc-400">Performance by target country, industry vertical, outreach channel & $0/mo cost ledger.</p>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <div className="rk-card p-5">
          <h2 className="mb-4 text-sm font-semibold text-zinc-200">Leads by Country</h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.countries || []}>
                <CartesianGrid stroke="#1d212b" vertical={false} />
                <XAxis dataKey="country" stroke="#71717a" fontSize={12} />
                <YAxis stroke="#71717a" fontSize={12} allowDecimals={false} />
                <Tooltip contentStyle={{ backgroundColor: "#12141a", border: "1px solid #2b3040", borderRadius: 8, fontSize: 12 }} />
                <Bar dataKey="count" fill="#8b5cf6" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rk-card p-5">
          <h2 className="mb-4 text-sm font-semibold text-zinc-200">Vertical Distribution</h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={data.industries || []} dataKey="count" nameKey="industry" innerRadius={50} outerRadius={85} paddingAngle={3}>
                  {(data.industries || []).map((_: any, i: number) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
                </Pie>
                <Tooltip contentStyle={{ backgroundColor: "#12141a", border: "1px solid #2b3040", borderRadius: 8, fontSize: 12 }} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="rk-card p-5">
        <h2 className="mb-3 text-sm font-semibold text-zinc-200">Cross-Channel Outreach Ledger Summary</h2>
        <div className="grid gap-3 sm:grid-cols-3">
          {(data.channels || []).map((ch: any) => (
            <div key={ch.channel} className="rounded-lg border border-[#23262f] bg-[#0e1015] p-3">
              <div className="text-[11px] uppercase tracking-wider text-zinc-500">{ch.channel.replaceAll("_", " ")}</div>
              <div className="font-mono-num mt-1 text-xl font-semibold text-zinc-100">{ch.count}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
