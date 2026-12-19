"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth";

export default function LoginPage() {
  const { login } = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    setBusy(true);
    try {
      await login(email, password);
      router.replace("/");
    } catch (error: any) {
      setErr(error.message || "Sign-in failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#0a0b0e] p-4">
      <div className="rk-card w-full max-w-sm p-6">
        <div className="mb-6 flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-zinc-100 text-sm font-bold text-zinc-950">RK</div>
          <div>
            <h1 className="text-base font-semibold text-zinc-100">RK Media Works</h1>
            <p className="text-xs text-zinc-500">Autonomous Client Acquisition Engine</p>
          </div>
        </div>
        <form onSubmit={onSubmit} className="space-y-4">
          <div>
            <label className="mb-1 block text-xs font-medium text-zinc-400">Owner Email</label>
            <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} className="rk-input w-full" />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-zinc-400">Password</label>
            <input type="password" required value={password} onChange={(e) => setPassword(e.target.value)} className="rk-input w-full" />
          </div>
          {err ? <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-2.5 text-xs text-rose-300">{err}</div> : null}
          <button type="submit" disabled={busy} className="rk-btn-primary w-full py-2.5">
            {busy ? "Signing in..." : "Sign in to Engine"}
          </button>
        </form>
        <p className="mt-4 text-center text-[11px] text-zinc-500">
          Default local mode: <span className="text-zinc-300">MOCK</span> (zero real emails sent).
        </p>
      </div>
    </div>
  );
}
