"use client";

const LABELS: Record<string, string> = {
  // Modes
  MOCK: "Demo Mode",
  SHADOW: "Safe Test Mode",
  LIVE: "Live Mode",
  // Lead Fit
  A_HOT: "Hot Fit",
  B_WARM: "Good Fit",
  C_LOW: "Low Fit",
  UNSCORED: "Not Checked",
  DISQUALIFIED: "Skipped",
  // Outreach Status
  NEVER_CONTACTED: "Ready",
  ALREADY_REACHED: "Already Contacted",
  IN_CONVERSATION: "Replied",
  EXISTING_CLIENT: "Current Client",
  COOLDOWN: "Paused (90d)",
  DO_NOT_CONTACT: "Don't Contact",
  RE_ENGAGE_ELIGIBLE: "Follow-up OK",
  // Drafts / Compliance
  OWNER_REVIEW: "Needs Your OK",
  AWAITING_APPROVAL: "Needs Your OK",
  PASSED: "Ready",
  FAILED_CITATION: "Needs Fix",
  FAILED_COMPLIANCE: "Blocked",
  APPROVED: "Approved",
  REJECTED: "Skipped",
  SENT: "Sent",
  PENDING: "Waiting",
  // Reply Intents
  INTERESTED: "Interested",
  PRICING_REQUEST: "Asked Pricing",
  PORTFOLIO_REQUEST: "Asked Samples",
  MEETING_REQUEST: "Wants a Call",
  NOT_INTERESTED: "Not Interested",
  UNSUBSCRIBE: "Opted Out",
  BOUNCE: "Bad Email",
  OUT_OF_OFFICE: "Away",
  OTHER: "Reply",
  // Channels
  INSTAGRAM_ASSISTED: "Instagram",
  WHATSAPP_ASSISTED: "WhatsApp",
  LINKEDIN_ASSISTED: "LinkedIn",
  EMAIL: "Email",
  // Health
  WARMING: "Warming Up",
  ACTIVE: "Connected",
  PAUSED: "Paused",
  VALID: "Verified",
  MX_OK: "Verified",
  INVALID: "Invalid",
  ALLOW: "OK to Send",
  BLOCK: "Blocked",
  OPPORTUNITY: "Hot",
  WARNING: "Check",
  CRITICAL: "Action Needed",
  INFO: "Update",
};

export function plainLabel(value: string): string {
  const key = (value || "").toUpperCase();
  return LABELS[key] || value.replaceAll("_", " ").toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase());
}

export function StatusBadge({ value }: { value: string }) {
  const v = (value || "").toUpperCase();
  let cls = "bg-zinc-800/70 text-zinc-300 border-zinc-700/60";
  if (["ACTIVE", "ALLOW", "PASSED", "APPROVED", "VALID", "MX_OK", "WON", "SENT", "A_HOT", "INTERESTED", "MEETING_REQUEST", "MEETING_BOOKED", "OPPORTUNITY", "NEVER_CONTACTED", "LIVE"].includes(v)) {
    cls = "bg-emerald-500/10 text-emerald-300 border-emerald-500/25";
  } else if (["WARMING", "PENDING", "SHADOW", "OWNER_REVIEW", "AWAITING_APPROVAL", "B_WARM", "PRICING_REQUEST", "PORTFOLIO_REQUEST", "ALREADY_REACHED", "COOLDOWN", "IN_CONVERSATION", "WARNING", "DRAFT"].includes(v)) {
    cls = "bg-amber-500/10 text-amber-300 border-amber-500/25";
  } else if (["BLOCK", "FAILED", "FAILED_CITATION", "FAILED_COMPLIANCE", "INVALID", "BOUNCE", "UNSUBSCRIBE", "DO_NOT_CONTACT", "ERROR", "CRITICAL", "REJECTED", "LOST", "DISQUALIFIED", "PAUSED"].includes(v)) {
    cls = "bg-rose-500/10 text-rose-300 border-rose-500/25";
  } else if (["EXISTING_CLIENT"].includes(v)) {
    cls = "bg-sky-500/10 text-sky-300 border-sky-500/25";
  }
  return (
    <span className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-medium whitespace-nowrap ${cls}`}>
      {plainLabel(v)}
    </span>
  );
}
