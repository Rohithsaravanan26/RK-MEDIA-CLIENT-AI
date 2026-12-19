"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { StatusBadge } from "@/components/StatusBadge";

export default function IntegrationsPage() {
  const [items, setItems] = useState<any[]>([]);
  const [msg, setMsg] = useState("");

  const load = () => apiFetch<any[]>("/integrations").then(setItems).catch(() => {});
  useEffect(() => {
    load();
  }, []);

  const togglePause = async (id: string, status: string) => {
    await apiFetch(`/integrations/${id}/pause?pause=${status !== "PAUSED"}`, { method: "POST" });
    load();
  };

  const testTelegram = async () => {
    const res = await apiFetch("/integrations/telegram/test", { method: "POST" });
    setMsg(res.ok ? "Telegram test alert sent!" : `Telegram status: ${res.detail} (fill TELEGRAM_BOT_TOKEN & TELEGRAM_OWNER_CHAT_ID in .env)`);
  };

  const connectGmail = async () => {
    try {
      const res = await apiFetch<{ auth_url: string }>("/integrations/gmail/oauth/start");
      window.location.href = res.auth_url;
    } catch (e: any) {
      setMsg(`Gmail OAuth error: ${e.message}`);
    }
  };

  const syncReplies = async () => {
    try {
      const res = await apiFetch<{ checked: number; new_lead_replies: number }>("/integrations/gmail/sync-replies", { method: "POST" });
      setMsg(`Checked ${res.checked} inbox messages — found ${res.new_lead_replies} new lead replies.`);
    } catch (e: any) {
      setMsg(e.message);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-zinc-100">Connections (Live Official APIs)</h1>
          <p className="mt-0.5 text-sm text-zinc-400">Encrypted AES-256-GCM credential vault · Official APIs only · Zero unauthorized scraping or DM bots.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button onClick={connectGmail} className="rk-btn-primary">Connect Gmail OAuth</button>
          <button onClick={syncReplies} className="rk-btn-secondary">Sync Gmail Replies</button>
          <button onClick={testTelegram} className="rk-btn-secondary">Test Telegram Alert</button>
        </div>
      </div>

      {msg ? <div className="rounded-lg border border-amber-500/25 bg-amber-500/10 px-4 py-2 text-xs text-amber-200">{msg}</div> : null}

      <div className="grid gap-4 md:grid-cols-2">
        {items.map((a) => (
          <div key={a.id} className="rk-card p-5">
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="text-sm font-semibold uppercase tracking-wide text-zinc-100">{a.provider}</div>
                <div className="mt-0.5 text-xs text-zinc-400">{a.account_identifier}</div>
              </div>
              <StatusBadge value={a.status} />
            </div>
            <div className="font-mono-num mt-4 grid grid-cols-3 gap-2 text-xs">
              <div className="rounded-lg bg-[#0e1015] p-2">
                <div className="text-[10px] text-zinc-500">DAILY CAP</div>
                <div className="text-zinc-200">{a.daily_quota_limit}</div>
              </div>
              <div className="rounded-lg bg-[#0e1015] p-2">
                <div className="text-[10px] text-zinc-500">HOURLY</div>
                <div className="text-zinc-200">{a.hourly_quota_limit}</div>
              </div>
              <div className="rounded-lg bg-[#0e1015] p-2">
                <div className="text-[10px] text-zinc-500">VAULT</div>
                <div className="text-zinc-200">{a.has_encrypted_credentials ? "AES-256" : "Env/Mock"}</div>
              </div>
            </div>
            <div className="mt-4 flex justify-end">
              <button onClick={() => togglePause(a.id, a.status)} className="rk-btn-secondary text-xs">
                {a.status === "PAUSED" ? "Enable" : "Pause"}
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
