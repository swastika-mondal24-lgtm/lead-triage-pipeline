import { useState } from "react";
import { lastBatchId, useBatch } from "../hooks/useBatch";
import { StatusBadge } from "./StatusBadge";
import { ErrorBox } from "./Notice";

export function CsvUpload({ onOpenLead }: { onOpenLead: (id: string) => void }) {
  const { batch, running, waitingFor, error, upload, resume, retryFailed } = useBatch();
  const [previous] = useState(lastBatchId());
  const c = batch?.counts;
  const handled = c ? c.DONE + c.FAILED + c.INVALID : 0;
  const percent = c && c.total ? Math.round((handled / c.total) * 100) : 0;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <input type="file" accept=".csv,text/csv" disabled={running} className="max-w-full text-sm"
          onChange={(e) => { const f = e.target.files?.[0]; if (f) void upload(f); e.target.value = ""; }} />
        <a href="/sample-leads.csv" download className="underline">Download a sample CSV</a>
        {!batch && previous && !running && (
          <button onClick={() => void resume(previous)} className="underline">Resume last batch</button>
        )}
      </div>
      <p className="text-xs text-gray-500">
        Columns: source, raw_text, optional external_id. Up to 100 rows, 1 MB. Rows are processed a few at a time
        to stay within the free AI limits, so 50 rows take a few minutes. You can refresh: progress is saved.
      </p>
      {error && <ErrorBox message={error} />}
      {batch && c && (
        <div className="space-y-2">
          <div className="h-2 w-full rounded bg-gray-100">
            <div className="h-2 rounded bg-gray-900 transition-all" style={{ width: `${percent}%` }} />
          </div>
          <p className="text-sm">
            {batch.filename}: {c.DONE} done, {c.QUEUED + c.PROCESSING} waiting, {c.INVALID} invalid, {c.FAILED} failed
            {running && (waitingFor ? ` (pausing ${waitingFor}s for the AI rate limit)` : " (processing...)")}
          </p>
          <div className="flex gap-3 text-sm">
            {c.FAILED > 0 && !running && <button onClick={() => void retryFailed()} className="underline">Retry failed rows</button>}
            {c.INVALID + c.FAILED > 0 && <a href={`/api/batches/${batch.id}/errors.csv`} className="underline">Download problem rows</a>}
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="text-gray-500">
                <tr><th className="p-1">Line</th><th className="p-1">Row</th><th className="p-1">Result</th><th className="p-1" /></tr>
              </thead>
              <tbody>
                {batch.rows.map((r) => (
                  <tr key={r.row_number} className="border-t align-top">
                    <td className="p-1">{r.row_number}</td>
                    <td className="max-w-xs truncate p-1" title={r.preview ?? ""}>{r.preview || <em>(empty)</em>}</td>
                    <td className="p-1">
                      <StatusBadge status={r.status} />{" "}
                      {r.lead_status && <StatusBadge status={r.lead_status} />}
                      {r.duplicate && <span className="ml-1 text-gray-500">duplicate</span>}
                      {r.error && <div className="text-rose-700">{r.error}</div>}
                    </td>
                    <td className="p-1">{r.lead_id && <button onClick={() => onOpenLead(r.lead_id!)} className="underline">Open</button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}