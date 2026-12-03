import { useState } from "react";
import { CsvUpload } from "../components/CsvUpload";
import { LeadForm } from "../components/LeadForm";

export function IntakePage({ onOpenLead }: { onOpenLead: (id: string) => void }) {
  const curl = `curl -X POST ${window.location.origin}/api/ingest \\
  -H "Content-Type: application/json" \\
  -d '{"source":"email","raw_text":"Hi, I am Aarav from Northstar Robotics (northstar.ai). Budget $12k. aarav@northstar.ai"}'`;

  const [copied, setCopied] = useState(false);

  async function copyCurl() {
    try {
      await navigator.clipboard.writeText(curl);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false); // clipboard blocked (e.g. plain http): the text is still selectable
    }
  }

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <section className="min-w-0 rounded border bg-white p-4">
        <h2 className="mb-3 font-semibold">Single lead</h2>
        <LeadForm onOpenLead={onOpenLead} />
      </section>
      <section className="min-w-0 rounded border bg-white p-4">
        <h2 className="mb-3 font-semibold">Bulk CSV upload</h2>
        <CsvUpload onOpenLead={onOpenLead} />
      </section>
      <section className="min-w-0 rounded border bg-white p-4 lg:col-span-2">
        <div className="mb-2 flex items-center gap-2">
          <h2 className="font-semibold">Webhook: POST /api/ingest</h2>
          <button type="button" onClick={() => void copyCurl()} className="ml-auto rounded border px-2 py-1 text-xs hover:bg-gray-50">
            {copied ? "Copied" : "Copy curl"}
          </button>
        </div>
        <pre className="overflow-x-auto rounded bg-gray-900 p-3 text-xs text-gray-100">{curl}</pre>
        <p className="mt-2 text-xs text-gray-500">
          No login needed. Missing, empty or non-string raw_text returns 400 with a JSON error. Full API docs at{" "}
          <a href="/api/docs" className="underline">/api/docs</a>.
        </p>
      </section>
    </div>
  );
}