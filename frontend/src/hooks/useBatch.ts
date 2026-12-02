import { useCallback, useEffect, useRef, useState } from "react";
import { getJson, postCsv, postJson } from "../api/client";
import type { Batch, BatchCounts } from "../types";

type ProcessResult = { waiting: boolean; retry_after_seconds: number; finished: boolean; counts: BatchCounts };
const LAST_BATCH_KEY = "lastBatchId";

function remember(id: string | null) {
  try {
    if (id) localStorage.setItem(LAST_BATCH_KEY, id);
    else localStorage.removeItem(LAST_BATCH_KEY);
  } catch {
    /* private mode: resume just won't be offered */
  }
}

export function lastBatchId(): string | null {
  try {
    return localStorage.getItem(LAST_BATCH_KEY);
  } catch {
    return null;
  }
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** Upload a CSV, then keep asking the backend to process the next chunk until nothing is queued. */
export function useBatch() {
  const [batch, setBatch] = useState<Batch | null>(null);
  const [running, setRunning] = useState(false);
  const [waitingFor, setWaitingFor] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const stopRef = useRef(false);

  const refresh = useCallback(async (id: string) => setBatch(await getJson<Batch>(`/batches/${id}`)), []);

  const run = useCallback(async (id: string) => {
    setRunning(true);
    setError(null);
    stopRef.current = false;
    let failures = 0;
    try {
      while (!stopRef.current) {
        let result: ProcessResult;
        try {
          result = await postJson<ProcessResult>(`/batches/${id}/process`);
          failures = 0;
        } catch (err) {
          failures += 1; // a network blip should not kill the batch; give up after 3 in a row
          if (failures >= 3) throw err;
          await sleep(2000);
          continue;
        }
        await refresh(id);
        if (result.finished) break;
        if (result.waiting) {
          // AI rate limit is full for this minute: wait, then continue. Nothing is lost.
          setWaitingFor(result.retry_after_seconds);
          await sleep(result.retry_after_seconds * 1000);
          setWaitingFor(0);
        }
      }
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setRunning(false);
    }
  }, [refresh]);

  const upload = useCallback(async (file: File) => {
    setError(null);
    setBatch(null);
    try {
      const created = await postCsv<{ batch_id: string }>(`/batches?filename=${encodeURIComponent(file.name)}`, file);
      remember(created.batch_id);
      await refresh(created.batch_id);
      await run(created.batch_id);
    } catch (err) {
      setError((err as Error).message);
    }
  }, [refresh, run]);

  const resume = useCallback(async (id: string) => {
    try {
      await refresh(id);
      await run(id);
    } catch (err) {
      remember(null);
      setError((err as Error).message);
    }
  }, [refresh, run]);

  const retryFailed = useCallback(async () => {
    if (!batch) return;
    await postJson(`/batches/${batch.id}/retry-failed`);
    await run(batch.id);
  }, [batch, run]);

  useEffect(() => () => { stopRef.current = true; }, []);

  return { batch, running, waitingFor, error, upload, resume, retryFailed };
}