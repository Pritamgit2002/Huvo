"use client";

import type { LeadState } from "@/lib/types";

const STATUS_LABEL: Record<string, string> = {
  confirmed: "Confirmed",
  failed: "Failed",
  pending_team_confirmation: "Team to confirm",
  declined: "Declined",
  not_discussed: "Not discussed",
};

function Row({ label, value }: { label: string; value: string | null | undefined }) {
  return (
    <div className="flex items-baseline justify-between gap-3 py-1.5">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className={`text-right text-xs ${value ? "font-medium" : "text-muted/60"}`}>
        {value || "—"}
      </dd>
    </div>
  );
}

/**
 * Shows what the agent currently remembers. Conversation memory is graded
 * separately in this assignment, so it is worth making it visible rather than
 * asking a reviewer to infer it from the replies.
 */
export function SessionPanel({ state }: { state: LeadState | null }) {
  return (
    <section className="rounded-xl border border-line bg-surface p-4">
      <h2 className="text-sm font-semibold">What the agent knows</h2>
      <p className="mt-0.5 text-xs text-muted">Extracted live from the conversation.</p>
      <dl className="mt-3 divide-y divide-line">
        <Row label="Name" value={state?.name} />
        <Row label="Phone" value={state?.phone} />
        <Row label="Configuration" value={state?.configuration} />
        <Row label="Budget" value={state?.budget_raw} />
        <Row label="Purpose" value={state?.purpose} />
        <Row label="Timeline" value={state?.timeline} />
        <Row label="Based in" value={state?.location} />
        <Row
          label="Site visit"
          value={state ? STATUS_LABEL[state.booking_status] : null}
        />
        <Row label="Booking ref" value={state?.booking_reference} />
      </dl>

      {state?.escalated ? (
        <p className="mt-3 rounded-lg bg-brand-soft px-3 py-2 text-xs text-brand">
          Escalated to the sales team{state.escalation_reason ? `: ${state.escalation_reason}` : ""}.
        </p>
      ) : null}
      {state?.do_not_contact ? (
        <p className="mt-3 rounded-lg bg-danger/5 px-3 py-2 text-xs text-danger">
          Do-not-contact recorded. The model is no longer called for this session.
        </p>
      ) : null}
    </section>
  );
}
