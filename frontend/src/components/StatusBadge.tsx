import type { LeadStatus } from "../types";

const STYLES: Record<string, string> = {
  AUTO_QUALIFIED: "bg-emerald-100 text-emerald-800",
  APPROVED: "bg-sky-100 text-sky-800",
  NEEDS_REVIEW: "bg-amber-100 text-amber-800",
  REJECTED: "bg-rose-100 text-rose-800",
  PROCESSING: "bg-gray-100 text-gray-700",
  DONE: "bg-emerald-100 text-emerald-800",
  QUEUED: "bg-gray-100 text-gray-700",
  FAILED: "bg-rose-100 text-rose-800",
  INVALID: "bg-rose-50 text-rose-700",
  DELIVERED: "bg-emerald-100 text-emerald-800",
  SKIPPED: "bg-gray-100 text-gray-600",
  NOT_SENT: "bg-gray-100 text-gray-600",
};

export function StatusBadge({ status }: { status: LeadStatus | string }) {
  return (
    <span className={`inline-block whitespace-nowrap rounded px-2 py-0.5 text-xs font-medium ${STYLES[status] ?? "bg-gray-100"}`}>
      {status.replace("_", " ")}
    </span>
  );
}