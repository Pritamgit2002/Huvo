/** Mirrors backend/models.py — LeadState and AnalyticsReport. */

export type BookingStatus =
  | "confirmed"
  | "failed"
  | "pending_team_confirmation"
  | "declined"
  | "not_discussed";

export interface LeadState {
  name: string | null;
  phone: string | null;
  configuration: "2BHK" | "3BHK" | null;
  budget_raw: string | null;
  purpose: string | null;
  timeline: string | null;
  location: string | null;
  language: string;
  booking_status: BookingStatus;
  booking_reference: string | null;
  booking_date: string | null;
  booking_time: string | null;
  booking_attempts: number;
  escalated: boolean;
  escalation_reason: string | null;
  do_not_contact: boolean;
  unknown_question_count: number;
  off_topic_count: number;
}

export interface BookingToolOutput {
  ok: boolean;
  status?: BookingStatus;
  booking_reference?: string;
  date?: string;
  time?: string;
  reason?: string;
  alternative_slots?: { date: string; time: string; label: string }[];
  message?: string;
  error?: string;
}

/** Loosely typed: the panel renders whatever the extractor returns. */
export type AnalyticsReport = Record<string, unknown>;

export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL !== undefined
    ? process.env.NEXT_PUBLIC_API_URL
    : "http://localhost:8000";
