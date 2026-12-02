import { useEffect, useState } from "react";
import { getJson, postJson, putJson } from "../api/client";
import { ErrorBox, Loading } from "../components/Notice";

export function SettingsPage() {
  const [url, setUrl] = useState("");
  const [loaded, setLoaded] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    getJson<{ webhook_url: string | null }>("/settings")
      .then((s) => setUrl(s.webhook_url ?? ""))
      .catch((e: Error) => setError(e.message))
      .finally(() => setLoaded(true));
  }, []);

  async function run(action: () => Promise<string>) {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      setMessage(await action());
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!loaded) return <Loading />;
  return (
    <section className="max-w-2xl space-y-3 rounded border bg-white p-4">
      <h2 className="font-semibold">Outbound webhook</h2>
      <p className="text-sm text-gray-600">
        Leads that become AUTO_QUALIFIED or are APPROVED are POSTed here as JSON. Works with webhook.site, Slack and
        Discord (the payload includes "text" and "content"). This app has no login, so this setting is shared by every
        visitor.
      </p>
      <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://webhook.site/..."
        className="w-full rounded border px-2 py-1.5 text-sm" />
      <div className="flex gap-2">
        <button disabled={busy} className="rounded bg-gray-900 px-3 py-1.5 text-sm text-white disabled:opacity-40"
          onClick={() => run(async () => {
            const saved = await putJson<{ webhook_url: string | null }>("/settings", { webhook_url: url || null });
            return saved.webhook_url ? "Saved." : "Webhook removed.";
          })}>Save</button>
        <button disabled={busy || !url} className="rounded border px-3 py-1.5 text-sm disabled:opacity-40"
          onClick={() => run(async () => {
            const r = await postJson<{ delivered: boolean; http_status: number | null; detail: string }>("/settings/test-webhook");
            return r.delivered ? `Test delivered (HTTP ${r.http_status}).` : `Test failed: ${r.http_status ?? ""} ${r.detail}`;
          })}>Send test</button>
      </div>
      {message && <p className="text-sm">{message}</p>}
      {error && <ErrorBox message={error} />}
    </section>
  );
}