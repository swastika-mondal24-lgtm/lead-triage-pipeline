import { useEffect, useState } from "react";
import { getJson } from "../api/client";
import { useLeads } from "../hooks/useLeads";
import type { LeadStats } from "../types";
import { StatusBadge } from "../components/StatusBadge";
import { Empty, ErrorBox, Loading } from "../components/Notice";

const FILTERS = [
  ["ALL", "All"], ["AUTO_QUALIFIED", "Auto-Qualified"], ["NEEDS_REVIEW", "Needs Review"],
  ["APPROVED", "Approved"], ["REJECTED", "Rejected"],
] as const;

export function LeadsPage({ onOpenLead, refreshKey }: { onOpenLead: (id: string) => void; refreshKey: number }) {
  const [filter, setFilter] = useState<string>("ALL");
  const { items, total, loading, error, reload } = useLeads(filter, refreshKey);
  const [stats, setStats] = useState<LeadStats | null>(null);

  // Counts for every tab. Re-fetched whenever the list reloads, so they never disagree for long.
  useEffect(() => {
    getJson<LeadStats>("/leads/stats").then(setStats).catch(() => setStats(null));
  }, [items]);

  return (
    <section className="rounded border bg-white p-4">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        {FILTERS.map(([value, label]) => (
          <button key={value} onClick={() => setFilter(value)}
            className={`rounded px-3 py-1 text-sm ${filter === value ? "bg-gray-900 text-white" : "border"}`}>
            {label}{stats ? ` (${stats[value]})` : ""}
          </button>
        ))}
        <div className="ml-auto flex gap-3 text-sm">
          <button onClick={() => void reload()} className="underline">Refresh</button>
          <a href={`/api/leads/export.csv?status=${filter}`} className="underline">Export CSV ({total})</a>
        </div>
      </div>
      {stats && stats.webhook_failed > 0 && (
        <p className="mb-3 rounded border border-amber-200 bg-amber-50 p-2 text-xs text-amber-800">
          {stats.webhook_failed} webhook delivery(s) failed. Open the lead and press Retry webhook.
        </p>
      )}
      {error && <ErrorBox message={error} onRetry={() => void reload()} />}
      {loading && items.length === 0 && <Loading />}
      {!loading && !error && items.length === 0 && <Empty text="No leads here yet. Submit one on the Intake tab." />}
      {items.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs text-gray-500">
              <tr><th className="p-2">Received</th><th className="p-2">Status</th><th className="p-2">Contact</th>
                <th className="p-2">Intent</th><th className="p-2">Why</th><th className="p-2">Webhook</th></tr>
            </thead>
            <tbody>
              {items.map((lead) => (
                <tr key={lead.lead_id} onClick={() => onOpenLead(lead.lead_id)} className="cursor-pointer border-t align-top hover:bg-gray-50">
                  <td className="whitespace-nowrap p-2 text-xs">{new Date(lead.created_at).toLocaleString()}</td>
                  <td className="p-2"><StatusBadge status={lead.status} /></td>
                  <td className="p-2">
                    <div>{lead.contact_name ?? lead.email ?? <em className="text-gray-400">unknown</em>}</div>
                    <div className="text-xs text-gray-500">{lead.company_name}</div>
                  </td>
                  <td className="p-2 text-xs">{lead.intent} {lead.confidence_score != null && `(${lead.confidence_score})`}</td>
                  <td className="max-w-xs p-2 text-xs text-gray-600">{lead.routing_reason}</td>
                  <td className="p-2"><StatusBadge status={lead.webhook_status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}