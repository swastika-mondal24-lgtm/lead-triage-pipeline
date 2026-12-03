import type { RouteCheck, TraceEvent } from "../types";

// The auto-qualify gates as they were evaluated when the lead was routed (saved in the "route" trace event).
// Older leads, routed before this existed, have no checklist, so nothing is shown for them.
export function RoutingChecklist({ trace }: { trace: TraceEvent[] }) {
  const routeEvents = trace.filter((e) => e.stage === "route" && Array.isArray(e.checks));
  const checks = routeEvents.length ? (routeEvents[routeEvents.length - 1].checks as RouteCheck[]) : [];
  if (checks.length === 0) return null;
  return (
    <ul className="mt-1 space-y-0.5 text-xs">
      {checks.map((c) => (
        <li key={c.check} className="flex gap-2">
          <span aria-hidden className={c.passed ? "text-emerald-700" : "text-rose-700"}>{c.passed ? "✓" : "✗"}</span>
          <span className="sr-only">{c.passed ? "passed:" : "failed:"}</span>
          <span>{c.check}</span>
          <span className="text-gray-500">({c.detail})</span>
        </li>
      ))}
    </ul>
  );
}