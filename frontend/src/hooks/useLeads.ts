import { useCallback, useEffect, useState } from "react";
import { getJson } from "../api/client";
import type { LeadSummary } from "../types";

export function useLeads(filter: string, refreshKey: number) {
  const [items, setItems] = useState<LeadSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await getJson<{ items: LeadSummary[]; total: number }>(`/leads?status=${filter}&limit=100`);
      setItems(data.items);
      setTotal(data.total);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }, [filter]);

  // refreshKey changes after an approve/reject in the drawer, so the table reloads.
  useEffect(() => { void reload(); }, [reload, refreshKey]);
  return { items, total, loading, error, reload };
}