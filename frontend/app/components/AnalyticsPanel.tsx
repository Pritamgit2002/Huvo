"use client";

import { useState } from "react";
import type { AnalyticsReport } from "@/lib/types";

interface Props {
  report: AnalyticsReport | null;
  loading: boolean;
  error: string | null;
  onGenerate: () => void;
  disabled: boolean;
}

function Field({ label, value }: { label: string; value: unknown }) {
  const text =
    value === null || value === undefined || value === ""
      ? "—"
      : typeof value === "object"
        ? JSON.stringify(value)
        : String(value);
  return (
    <div className="flex items-baseline justify-between gap-3 py-1.5">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="max-w-[60%] text-right text-xs font-medium">{text}</dd>
    </div>
  );
}

export function AnalyticsPanel({ report, loading, error, onGenerate, disabled }: Props) {
  const [showRaw, setShowRaw] = useState(false);

  const section = (key: string) => (report?.[key] ?? {}) as Record<string, unknown>;
  const qualification = section("qualification");
  const requirement = section("requirement");
  const siteVisit = section("site_visit");
  const followUp = section("follow_up");

  return (
    <section className="rounded-xl border border-line bg-surface p-4">
      <h2 className="text-sm font-semibold">Conversation analytics</h2>
      <p className="mt-0.5 text-xs text-muted">
        Generated after the conversation ends, by a separate extraction pass.
      </p>

      <button
        type="button"
        onClick={onGenerate}
        disabled={disabled || loading}
        className="mt-3 w-full rounded-lg bg-brand px-3 py-2 text-xs font-medium text-white transition hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
      >
        {loading ? "Analysing conversation…" : "End conversation & generate analytics"}
      </button>

      {error ? (
        <p className="mt-3 rounded-lg bg-danger/5 px-3 py-2 text-xs text-danger">{error}</p>
      ) : null}

      {report ? (
        <>
          <dl className="mt-3 divide-y divide-line">
            <Field label="Outcome" value={report.outcome} />
            <Field label="Interest" value={qualification.interest_level} />
            <Field label="Score" value={qualification.interest_score} />
            <Field label="Qualification" value={qualification.status} />
            <Field label="Configuration" value={requirement.configuration_interest} />
            <Field label="Budget (₹)" value={requirement.budget_max_inr ?? requirement.budget_raw} />
            <Field label="Timeline" value={requirement.purchase_timeline} />
            <Field label="Site visit" value={siteVisit.status} />
            <Field label="Follow-up" value={followUp.required ? "Required" : "No"} />
            <Field label="Objections" value={(report.objections_raised as string[])?.join(", ")} />
            <Field
              label="Unanswered"
              value={(report.unanswered_questions as string[])?.join("; ")}
            />
          </dl>

          {report.summary ? (
            <p className="mt-3 rounded-lg bg-brand-soft px-3 py-2 text-xs text-brand">
              {String(report.summary)}
            </p>
          ) : null}
          {report.next_best_action ? (
            <p className="mt-2 text-xs text-muted">
              <span className="font-medium text-foreground">Next: </span>
              {String(report.next_best_action)}
            </p>
          ) : null}

          <button
            type="button"
            onClick={() => setShowRaw((v) => !v)}
            className="mt-3 text-xs text-muted underline underline-offset-2"
          >
            {showRaw ? "Hide" : "Show"} raw JSON
          </button>
          {showRaw ? (
            <pre className="mt-2 max-h-72 overflow-auto rounded-lg bg-background p-3 font-mono text-[10px] leading-relaxed">
              {JSON.stringify(report, null, 2)}
            </pre>
          ) : null}
        </>
      ) : null}
    </section>
  );
}
