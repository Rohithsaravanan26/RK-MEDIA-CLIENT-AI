"use client";

export function MetricCard({
  label,
  value,
  sub,
  accent = "zinc",
}: {
  label: string;
  value: string | number;
  sub?: string;
  accent?: "emerald" | "amber" | "violet" | "rose" | "zinc";
}) {
  const dot =
    accent === "emerald"
      ? "bg-emerald-400"
      : accent === "amber"
      ? "bg-amber-400"
      : accent === "violet"
      ? "bg-violet-400"
      : accent === "rose"
      ? "bg-rose-400"
      : "bg-zinc-500";
  return (
    <div className="rk-card p-4">
      <div className="flex items-center gap-2 text-[11px] font-medium uppercase tracking-wider text-zinc-400">
        <span className={`h-1.5 w-1.5 rounded-full ${dot}`} />
        {label}
      </div>
      <div className="font-mono-num mt-2 text-2xl font-semibold text-zinc-100">{value}</div>
      {sub ? <div className="mt-1 text-xs text-zinc-500">{sub}</div> : null}
    </div>
  );
}
