import { useEffect, useState } from "react";
import { getJson } from "./api/client";
import { LeadDrawer } from "./components/LeadDrawer";
import { IntakePage } from "./pages/IntakePage";
import { LeadsPage } from "./pages/LeadsPage";
import { SettingsPage } from "./pages/SettingsPage";

type Tab = "intake" | "leads" | "settings";
type Health = { status: string; database?: string };

export default function App() {
  const [tab, setTab] = useState<Tab>("intake");
  const [openLead, setOpenLead] = useState<string | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const [health, setHealth] = useState<Health | null>(null);

  useEffect(() => {
    getJson<Health>("/health").then(setHealth).catch(() => setHealth({ status: "unreachable" }));
  }, []);

  return (
    <div className="min-h-screen bg-gray-50 font-sans text-gray-900">
      <header className="border-b bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-3 px-4 py-3">
          <h1 className="text-lg font-semibold">Lead Triage Pipeline</h1>
          <nav className="flex gap-1">
            {(["intake", "leads", "settings"] as Tab[]).map((t) => (
              <button key={t} onClick={() => setTab(t)}
                className={`rounded px-3 py-1 text-sm capitalize ${tab === t ? "bg-gray-900 text-white" : "hover:bg-gray-100"}`}>
                {t}
              </button>
            ))}
          </nav>
          <span className={`ml-auto text-xs ${health?.status === "ok" ? "text-emerald-700" : "text-rose-700"}`}>
            {health ? `API ${health.status}${health.database ? ` · DB ${health.database}` : ""}` : "checking API..."}
          </span>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-6">
        {tab === "intake" && <IntakePage onOpenLead={setOpenLead} />}
        {tab === "leads" && <LeadsPage onOpenLead={setOpenLead} refreshKey={refreshKey} />}
        {tab === "settings" && <SettingsPage />}
      </main>
      {openLead && (
        <LeadDrawer leadId={openLead} onClose={() => setOpenLead(null)} onChanged={() => setRefreshKey((k) => k + 1)} />
      )}
    </div>
  );
}