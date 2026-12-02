import { useEffect, useState } from "react";
import { getJson } from "./api/client";

type Health = { status: string; database?: string };

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getJson<Health>("/health")
      .then(setHealth)
      .catch((e: Error) => setError(e.message));
  }, []);

  return (
    <main className="mx-auto max-w-3xl p-6 font-sans">
      <h1 className="text-2xl font-semibold">Lead Triage Pipeline</h1>
      <p className="mt-2 text-sm text-gray-600">
        Backend: {error ? <span className="text-red-600">{error}</span> : health ? health.status : "checking..."}
        {health?.database && <> · Database: {health.database}</>}
      </p>
    </main>
  );
}