"use client";

import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { API_BASE, apiFetch, getStoredToken } from "./api";

export interface LiveBadges {
  quick_send: number;
  quick_social: number;
  quick_emails: number;
  replies: number;
  execution_mode: string;
  global_paused: boolean;
}

export interface AutopilotStep {
  step: number;
  total: number;
  message: string;
  done?: boolean;
}

interface ToastItem {
  id: number;
  text: string;
  tone: "ok" | "warn" | "info";
}

interface RealtimeCtx {
  connected: boolean;
  version: number;
  badges: LiveBadges;
  autopilotStep: AutopilotStep | null;
  refreshBadges: () => void;
  pushToast: (text: string, tone?: "ok" | "warn" | "info") => void;
}

const DEFAULT_BADGES: LiveBadges = {
  quick_send: 0,
  quick_social: 0,
  quick_emails: 0,
  replies: 0,
  execution_mode: "SHADOW",
  global_paused: false,
};

const Context = createContext<RealtimeCtx>({
  connected: false,
  version: 0,
  badges: DEFAULT_BADGES,
  autopilotStep: null,
  refreshBadges: () => {},
  pushToast: () => {},
});

export function RealtimeProvider({ children }: { children: React.ReactNode }) {
  const [connected, setConnected] = useState(false);
  const [version, setVersion] = useState(0);
  const [badges, setBadges] = useState<LiveBadges>(DEFAULT_BADGES);
  const [autopilotStep, setAutopilotStep] = useState<AutopilotStep | null>(null);
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const toastSeq = useRef(0);

  const pushToast = useCallback((text: string, tone: "ok" | "warn" | "info" = "ok") => {
    const id = ++toastSeq.current;
    setToasts((prev) => [...prev.slice(-3), { id, text, tone }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 3600);
  }, []);

  const refreshBadges = useCallback(() => {
    if (!getStoredToken()) return;
    apiFetch<LiveBadges>("/events/badges").then(setBadges).catch(() => {});
  }, []);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) return;

    refreshBadges();
    let es: EventSource | null = null;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;
    let stopped = false;

    const connect = () => {
      if (stopped) return;
      const tok = getStoredToken();
      if (!tok) return;
      es = new EventSource(`${API_BASE}/events/stream?token=${encodeURIComponent(tok)}`);

      es.addEventListener("connected", () => {
        setConnected(true);
        refreshBadges();
      });

      es.addEventListener("data.changed", () => {
        setVersion((v) => v + 1);
        refreshBadges();
      });

      es.addEventListener("system.status", () => {
        setVersion((v) => v + 1);
        refreshBadges();
      });

      es.addEventListener("autopilot.step", (ev: MessageEvent) => {
        try {
          const parsed = JSON.parse(ev.data);
          setAutopilotStep(parsed.data);
          if (parsed.data?.done) {
            setTimeout(() => setAutopilotStep(null), 4000);
          }
        } catch {
          // ignore
        }
      });

      es.addEventListener("reply.received", (ev: MessageEvent) => {
        try {
          const parsed = JSON.parse(ev.data);
          const d = parsed.data || {};
          pushToast(`New reply from ${d.company || "a prospect"} (${(d.classification || "REPLY").replaceAll("_", " ")})`, "info");
        } catch {
          // ignore
        }
        setVersion((v) => v + 1);
        refreshBadges();
      });

      es.addEventListener("outbox.processed", (ev: MessageEvent) => {
        try {
          const parsed = JSON.parse(ev.data);
          if (parsed.data?.processed) {
            pushToast(`AI automatically processed ${parsed.data.processed} queued step(s).`, "ok");
          }
        } catch {
          // ignore
        }
        setVersion((v) => v + 1);
        refreshBadges();
      });

      es.onerror = () => {
        setConnected(false);
        es?.close();
        if (!stopped) retryTimer = setTimeout(connect, 4000);
      };
    };

    connect();

    return () => {
      stopped = true;
      if (retryTimer) clearTimeout(retryTimer);
      es?.close();
    };
  }, [pushToast, refreshBadges]);

  return (
    <Context.Provider value={{ connected, version, badges, autopilotStep, refreshBadges, pushToast }}>
      {children}
      {/* Calm Floating Toast Stack (zero layout shift!) */}
      <div aria-live="polite" className="pointer-events-none fixed bottom-20 right-4 z-[70] flex w-80 max-w-[calc(100vw-2rem)] flex-col gap-2 lg:bottom-5">
        {toasts.map((t) => (
          <div
            key={t.id}
            className={`pointer-events-auto rounded-xl border px-3.5 py-2.5 text-xs font-medium shadow-xl backdrop-blur-md transition ${
              t.tone === "warn"
                ? "border-amber-500/35 bg-[#19150c]/95 text-amber-200"
                : t.tone === "info"
                ? "border-sky-500/35 bg-[#0e1722]/95 text-sky-200"
                : "border-emerald-500/35 bg-[#0d1c16]/95 text-emerald-200"
            }`}
          >
            {t.text}
          </div>
        ))}
      </div>
    </Context.Provider>
  );
}

export const useRealtime = () => useContext(Context);
