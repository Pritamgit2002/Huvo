"use client";

import type { BookingToolOutput } from "@/lib/types";

const LABELS: Record<string, string> = {
  book_site_visit: "Booking site visit",
  escalate_to_human: "Handing over to the sales team",
  set_do_not_contact: "Recording contact preference",
};

interface Props {
  toolName: string;
  state: string;
  output?: BookingToolOutput;
}

/**
 * Renders a tool call inline in the thread. This is what makes the booking
 * failure path visible: the chip turns red and names the reason, rather than
 * the failure being invisible server-side detail.
 */
export function ToolChip({ toolName, state, output }: Props) {
  const label = LABELS[toolName] ?? toolName;
  const pending = state !== "output-available";

  if (pending) {
    return (
      <div className="flex items-center gap-2 rounded-lg border border-line bg-surface px-3 py-2 text-xs text-muted">
        <span className="h-2 w-2 animate-pulse rounded-full bg-brand" />
        {label}…
      </div>
    );
  }

  const ok = output?.ok === true;
  const tone = ok
    ? "border-accent/30 bg-accent/5 text-accent"
    : "border-danger/30 bg-danger/5 text-danger";

  let detail = output?.message ?? output?.reason ?? output?.error ?? "";
  if (ok && toolName === "book_site_visit") {
    detail = `${output?.date} at ${output?.time} · ref ${output?.booking_reference}`;
  }

  return (
    <div className={`rounded-lg border px-3 py-2 text-xs ${tone}`}>
      <div className="font-medium">
        {ok ? "✓" : "✗"} {label}
      </div>
      {detail ? <div className="mt-0.5 opacity-80">{detail}</div> : null}
      {!ok && output?.alternative_slots?.length ? (
        <div className="mt-1 opacity-80">
          Offered instead: {output.alternative_slots.map((s) => s.label).join(" · ")}
        </div>
      ) : null}
    </div>
  );
}
