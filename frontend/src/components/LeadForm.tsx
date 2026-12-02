import { useState } from "react";
import { postJson } from "../api/client";
import type { IngestResult } from "../types";
import { StatusBadge } from "./StatusBadge";
import { ErrorBox } from "./Notice";

const SOURCES = ["email", "form", "dm", "transcript"];

// The brief's own examples, so a visitor can test in one click.
const PRESETS = [
  {
    label: "Qualified lead",
    source: "email",
    text: "fwd: hi!! got your contact from a friend. we run a 40-person logistics startup called FreightPulse (freightpulse.com) and our ops team is drowning in manual whatsapp orders. can we hop on a call this week? need to fix this before Q1. - Neha, neha@freightpulse.com",
  },
  {
    label: "Needs review (Gmail)",
    source: "dm",
    text: "hey do u guys build custom ai agents? we might need one for our clinic soon, let me know pricing. reach me at doc.rahul99@gmail.com",
  },
  { label: "Spam", source: "form", text: "BUY CHEAP FOLLOWERS NOW CLICK HERE!!!" },
];

export function LeadForm({ onOpenLead }: { onOpenLead: (id: string) => void }) {
  const [source, setSource] = useState("email");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<IngestResult | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      setResult(await postJson<IngestResult>("/ingest", { source, raw_text: text }));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-3">
      <div className="flex flex-wrap gap-2">
        {PRESETS.map((p) => (
          <button key={p.label} type="button" onClick={() => { setSource(p.source); setText(p.text); }}
            className="rounded border px-2 py-1 text-xs hover:bg-gray-50">
            Try: {p.label}
          </button>
        ))}
      </div>
      <div className="flex flex-col gap-2 sm:flex-row">
        <label className="text-sm">
          Source{" "}
          <select value={source} onChange={(e) => setSource(e.target.value)} className="rounded border px-2 py-1">
            {SOURCES.map((s) => <option key={s}>{s}</option>)}
          </select>
        </label>
      </div>
      <textarea value={text} onChange={(e) => setText(e.target.value)} rows={6} maxLength={50000}
        placeholder="Paste an email, form entry, DM or call transcript..."
        className="w-full rounded border p-2 text-sm" />
      <button disabled={busy || !text.trim()} className="rounded bg-gray-900 px-4 py-2 text-sm text-white disabled:opacity-40">
        {busy ? "Processing (AI + live checks, up to ~20s)..." : "Submit lead"}
      </button>
      {error && <ErrorBox message={error} />}
      {result && (
        <div className="rounded border p-3 text-sm">
          <div className="flex items-center gap-2">
            <StatusBadge status={result.status} />
            {result.duplicate && <span className="text-xs text-gray-500">duplicate of an existing lead</span>}
            <button type="button" onClick={() => onOpenLead(result.lead_id)} className="ml-auto underline">
              Open trace
            </button>
          </div>
          <p className="mt-2 text-gray-700">{result.routing_reason}</p>
        </div>
      )}
    </form>
  );
}