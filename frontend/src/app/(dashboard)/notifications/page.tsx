"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { StatusBadge } from "@/components/StatusBadge";

export default function NotificationsPage() {
  const [notifs, setNotifs] = useState<any[]>([]);
  const [approvals, setApprovals] = useState<any[]>([]);

  const load = () => {
    apiFetch<any[]>("/notifications").then(setNotifs).catch(() => {});
    apiFetch<any[]>("/approvals").then(setApprovals).catch(() => {});
  };
  useEffect(() => {
    load();
  }, []);

  const decide = async (id: string, decision: "APPROVED" | "REJECTED") => {
    await apiFetch(`/approvals/${id}/decide`, { method: "POST", body: JSON.stringify({ decision }) });
    load();
  };

  const markRead = async (id: string) => {
    await apiFetch(`/notifications/${id}/read`, { method: "POST" });
    load();
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-zinc-100">Notifications & Owner Approvals</h1>
        <p className="mt-0.5 text-sm text-zinc-400">Positive replies, pricing requests, compliance alerts, account failures & pending approvals.</p>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <div className="rk-card p-5">
          <h2 className="mb-3 text-sm font-semibold text-zinc-200">Pending Approvals ({approvals.filter((a) => a.status === "PENDING").length})</h2>
          <div className="space-y-2.5">
            {approvals.map((a) => (
              <div key={a.id} className="rounded-lg border border-[#23262f] bg-[#0e1015] p-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-medium text-zinc-200">{a.request_type.replaceAll("_", " ")}</span>
                  <StatusBadge value={a.status} />
                </div>
                <p className="mt-1 text-xs text-zinc-400">{a.summary}</p>
                {a.status === "PENDING" ? (
                  <div className="mt-2.5 flex gap-2">
                    <button onClick={() => decide(a.id, "APPROVED")} className="rk-btn-primary py-1 text-xs">Approve</button>
                    <button onClick={() => decide(a.id, "REJECTED")} className="rk-btn-secondary py-1 text-xs">Reject</button>
                  </div>
                ) : null}
              </div>
            ))}
          </div>
        </div>

        <div className="rk-card p-5">
          <h2 className="mb-3 text-sm font-semibold text-zinc-200">Alerts Feed</h2>
          <div className="space-y-2.5">
            {notifs.map((n) => (
              <div key={n.id} className={`rounded-lg border p-3 ${n.is_read ? "border-[#1d2029] bg-[#0c0e13]" : "border-[#2f3546] bg-[#121621]"}`}>
                <div className="flex items-start justify-between gap-2">
                  <div className="text-xs font-semibold text-zinc-100">{n.title}</div>
                  <StatusBadge value={n.severity} />
                </div>
                <p className="mt-1 text-xs text-zinc-400">{n.body}</p>
                <div className="mt-2 flex items-center justify-between text-[11px] text-zinc-500">
                  <span>Channels: {(n.dispatched_channels || []).join(", ")}</span>
                  {!n.is_read ? (
                    <button onClick={() => markRead(n.id)} className="text-emerald-400 hover:underline cursor-pointer">Mark read</button>
                  ) : null}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
