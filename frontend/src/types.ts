export type LeadStatus = "PROCESSING" | "AUTO_QUALIFIED" | "NEEDS_REVIEW" | "APPROVED" | "REJECTED";

export type Extracted = {
  contact_name: string | null;
  email: string | null;
  company_name: string | null;
  company_domain: string | null;
  intent: "SALES" | "PARTNERSHIP" | "SUPPORT" | "SPAM" | "UNKNOWN";
  urgency: "HIGH" | "MEDIUM" | "LOW";
  budget: string | null;
  summary: string;
  confidence_score: number;
  missing_fields: string[];
};

export type Enrichment = {
  domain_valid: boolean;
  is_free_email: boolean;
  website_live: boolean;
  website_status_code: number | null;
  website_title: string | null;
  enrichment_errors: string[];
};

export type TraceEvent = { at: string; stage: string; [key: string]: unknown };

export type LeadSummary = {
  lead_id: string;
  created_at: string;
  source: string;
  status: LeadStatus;
  contact_name: string | null;
  email: string | null;
  company_name: string | null;
  intent: string | null;
  urgency: string | null;
  confidence_score: number | null;
  routing_reason: string | null;
  llm_failed: boolean;
  duplicate_count: number;
  webhook_status: string;
};

export type Lead = {
  lead_id: string;
  created_at: string;
  updated_at: string;
  source: string;
  external_id: string | null;
  raw_text: string;
  status: LeadStatus;
  extracted: Extracted | null;
  enrichment: Enrichment | null;
  routing_reason: string | null;
  llm_failed: boolean;
  duplicate_count: number;
  trace: TraceEvent[];
  webhook_status: string;
  webhook_attempts: number;
  webhook_last_code: number | null;
  webhook_last_response: string | null;
  webhook_last_at: string | null;
};

export type IngestResult = {
  lead_id: string;
  status: LeadStatus;
  extracted: Extracted;
  enrichment: Enrichment;
  routing_reason: string;
  duplicate: boolean;
};

export type BatchCounts = { QUEUED: number; PROCESSING: number; DONE: number; FAILED: number; INVALID: number; total: number };

export type BatchRow = {
  row_number: number;
  source: string | null;
  preview: string | null;
  status: "INVALID" | "QUEUED" | "PROCESSING" | "DONE" | "FAILED";
  error: string | null;
  lead_id: string | null;
  lead_status: LeadStatus | null;
  duplicate: boolean;
};

export type Batch = { id: string; filename: string; total_rows: number; rows: BatchRow[]; counts: BatchCounts };

export type RouteCheck = { check: string; passed: boolean; detail: string };

export type LeadStats = Record<LeadStatus | "ALL", number> & { webhook_failed: number };