import { useCallback, useEffect, useState } from "react";
import { getJson, patchJson, postJson } from "../api/client";
import type { Extracted, Lead } from "../types";
import { StatusBadge } from "./StatusBadge";
import { ErrorBox, Loading } from "./Notice";
import { RoutingChecklist } from "./RoutingChecklist";

const EDITABLE: (keyof Extracted)[] = ["contact_name", "email", "company_name", "company_domain", "budget", "summary"];
const INTENTS = ["SALES", "PARTNERSHIP", "SUPPORT", "SPAM", "UNKNOWN"];
const URGENCIES = ["HIGH", "MEDIUM", "LOW"];

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-1">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-gray-500">{title}</h3>
      {children}
    </section>
  );
}

export function LeadDrawer({ leadId, onClose, onChanged }: { leadId: string; onClose: () => void; onChanged: () => void }) {
  const [lead, setLead] = useState<Lead | null>(null);
  const [draft, setDraft] = useState<Partial<Extracted>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const data = await getJson<Lead>(`/leads/${leadId}`);
      setLead(data);
      setDraft(data.extracted ?? {});
    } catch (err) {
      setError((err as Error).message);
    }
  }, [leadId]);

  useEffect(() => { void load(); }, [load]);

  async function act(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      await load();
      onChanged();
    } catch (err) {
      setError((err as Error).message);
      await load(); // show the real current state, e.g. after a 409 from a double click
    } finally {
      setBusy(false);
    }
  }

  const reviewable = lead?.status === "NEEDS_REVIEW";
  const changed = lead?.extracted
    ? Object.fromEntries(Object.entries(draft).filter(([k, v]) => k !== "missing_fields" && v !== lead.extracted![k as keyof Extracted]))
    : {};

  return (
    <div className="fixed inset-0 z-10 flex justify-end bg-black/30" onClick={onClose}>
      <aside className="h-full w-full max-w-2xl space-y-5 overflow-y-auto bg-white p-5 shadow-xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center gap-3">
          <h2 className="text-lg font-semibold">Lead</h2>
          {lead && <StatusBadge status={lead.status} />}
          <button onClick={onClose} className="ml-auto text-sm underline">Close</button>
        </div>
        {error && <ErrorBox message={error} />}
        {!lead && !error && <Loading />}
        {lead && (
          <>
            <Section title="Routing decision">
              <p className="text-sm">{lead.routing_reason ?? "Still processing."}</p>
                <RoutingChecklist trace={lead.trace} />
              <p className="text-xs text-gray-500">
                {lead.source} · received {new Date(lead.created_at).toLocaleString()} · seen {lead.duplicate_count + 1} time(s)
              </p>
            </Section>

            <Section title="Raw input">
              <pre className="max-h-48 overflow-auto whitespace-pre-wrap rounded bg-gray-50 p-2 text-xs">{lead.raw_text}</pre>
            </Section>

            <Section title={reviewable ? "Extracted fields (editable)" : "Extracted fields"}>
              {reviewable ? (
                <div className="grid gap-2 sm:grid-cols-2">
                  {EDITABLE.map((field) => (
                    <label key={field} className="text-xs">
                      {field}
                      <input value={(draft[field] as string | null) ?? ""} disabled={busy}
                        onChange={(e) => setDraft({ ...draft, [field]: e.target.value || null })}
                        className="mt-0.5 w-full rounded border px-2 py-1 text-sm" />
                    </label>
                  ))}
                  <label className="text-xs">intent
                    <select value={draft.intent ?? "UNKNOWN"} onChange={(e) => setDraft({ ...draft, intent: e.target.value as Extracted["intent"] })}
                      className="mt-0.5 w-full rounded border px-2 py-1 text-sm">{INTENTS.map((i) => <option key={i}>{i}</option>)}</select>
                  </label>
                  <label className="text-xs">urgency
                    <select value={draft.urgency ?? "LOW"} onChange={(e) => setDraft({ ...draft, urgency: e.target.value as Extracted["urgency"] })}
                      className="mt-0.5 w-full rounded border px-2 py-1 text-sm">{URGENCIES.map((u) => <option key={u}>{u}</option>)}</select>
                  </label>
                </div>
              ) : (
                <pre className="overflow-auto rounded bg-gray-50 p-2 text-xs">{JSON.stringify(lead.extracted, null, 2)}</pre>
              )}
              {lead.llm_failed && <p className="text-xs text-amber-700">The AI step failed for this lead, so a person must read it.</p>}
            </Section>

            {reviewable && (
              <div className="flex flex-wrap gap-2">
                <button disabled={busy || Object.keys(changed).length === 0}
                  onClick={() => act(() => patchJson(`/leads/${leadId}`, changed))}
                  className="rounded border px-3 py-1.5 text-sm disabled:opacity-40">Save edits</button>
                <button disabled={busy} onClick={() => act(() => postJson(`/leads/${leadId}/approve`))}
                  className="rounded bg-emerald-700 px-3 py-1.5 text-sm text-white disabled:opacity-40">Approve and send</button>
                <button disabled={busy} onClick={() => act(() => postJson(`/leads/${leadId}/reject`))}
                  className="rounded bg-rose-700 px-3 py-1.5 text-sm text-white disabled:opacity-40">Reject</button>
                {lead.llm_failed && (
                  <button disabled={busy} onClick={() => act(() => postJson(`/leads/${leadId}/reprocess`))}
                    className="rounded border px-3 py-1.5 text-sm disabled:opacity-40">Re-run AI extraction</button>
                )}
              </div>
            )}

            <Section title="Live enrichment">
              <pre className="overflow-auto rounded bg-gray-50 p-2 text-xs">{JSON.stringify(lead.enrichment, null, 2)}</pre>
            </Section>

            <Section title="Outbound webhook">
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <StatusBadge status={lead.webhook_status} />
                <span className="text-xs text-gray-500">
                  {lead.webhook_attempts} attempt(s){lead.webhook_last_code ? `, last HTTP ${lead.webhook_last_code}` : ""}
                </span>
                {(lead.status === "AUTO_QUALIFIED" || lead.status === "APPROVED") && lead.webhook_status !== "DELIVERED" && (
                  <button disabled={busy} onClick={() => act(() => postJson(`/leads/${leadId}/retry-webhook`))}
                    className="rounded border px-2 py-1 text-xs">Retry webhook</button>
                )}
              </div>
              {lead.webhook_last_response && <p className="break-all text-xs text-gray-600">Response: {lead.webhook_last_response}</p>}
            </Section>

            <Section title="Execution trace">
              <ol className="space-y-2 border-l pl-4 text-xs">
                {lead.trace.map((event, i) => {
                  const { at, stage, ...details } = event;
                  return (
                    <li key={i}>
                      <span className="font-medium">{stage}</span>{" "}
                      <span className="text-gray-500">{new Date(at).toLocaleTimeString()}</span>
                      <pre className="whitespace-pre-wrap text-gray-600">{JSON.stringify(details)}</pre>
                    </li>
                  );
                })}
              </ol>
            </Section>
          </>
        )}
      </aside>
    </div>
  );
}