import { useState, type ReactNode } from "react";
import {
  Hospital,
  Mic,
  RefreshCw,
  Users,
  WifiOff,
} from "lucide-react";
import { useCareSession } from "../../hooks/useCareSession";
import { CaregiverOverviewPanel } from "../caregiver/CaregiverOverviewPanel";
import { DischargeSetupPanel } from "../discharge/DischargeSetupPanel";
import { ParentVoiceConsole } from "../patient/ParentVoiceConsole";
import { TopStatusBar } from "./TopStatusBar";

export type InspectorTab = "caregiver" | "setup";
export type MobileTab = "speak" | "family" | "setup";

export interface SplitScreenJudgeShellProps {
  patientSlot?: ReactNode;
  caregiverSlot?: ReactNode;
  setupSlot?: ReactNode;
}

export function SplitScreenJudgeShell({
  patientSlot,
  caregiverSlot,
  setupSlot,
}: SplitScreenJudgeShellProps) {
  const {
    patientId,
    preferredLanguage,
    dashboard,
    latestVoiceTurn,
    connectionStatus,
    isLoadingDashboard,
    isResetting,
    lastError,
    setPreferredLanguage,
    refreshHealth,
    refreshDashboard,
    resetDemoAndSync,
  } = useCareSession();

  const [inspectorTab, setInspectorTab] = useState<InspectorTab>("caregiver");
  const [mobileTab, setMobileTab] = useState<MobileTab>("speak");

  const handleRetryConnection = () => {
    void refreshHealth();
    void refreshDashboard(patientId);
  };

  const handleSelectDesktopTab = (tab: InspectorTab) => {
    setInspectorTab(tab);
    setMobileTab(tab === "caregiver" ? "family" : "setup");
    if (tab === "caregiver") {
      void refreshDashboard(patientId);
    }
  };

  const handleSelectMobileTab = (tab: MobileTab) => {
    setMobileTab(tab);
    if (tab === "family") {
      setInspectorTab("caregiver");
      void refreshDashboard(patientId);
    } else if (tab === "setup") {
      setInspectorTab("setup");
    }
  };

  const patientView = patientSlot ?? <ParentVoiceConsole />;

  const caregiverView = caregiverSlot ?? (
    <CaregiverOverviewPanel
      dashboard={dashboard}
      latestVoiceTurn={latestVoiceTurn}
      isLoading={isLoadingDashboard}
      onRefresh={() => void refreshDashboard(patientId)}
    />
  );

  const setupView = setupSlot ?? (
    <DischargeSetupPanel
      preferredLanguage={preferredLanguage}
      onChangeLanguage={setPreferredLanguage}
      dashboard={dashboard}
      isResetting={isResetting}
      onResetDemo={() => void resetDemoAndSync()}
    />
  );

  return (
    <div className="min-h-screen w-full overflow-x-hidden bg-slate-100 text-slate-950">
      <TopStatusBar
        patient={dashboard?.patient ?? null}
        connectionStatus={connectionStatus}
        preferredLanguage={preferredLanguage}
        onRetryConnection={handleRetryConnection}
      />

      {connectionStatus === "offline" && (
        <div
          role="status"
          data-testid="offline-banner"
          className="border-b border-amber-300 bg-amber-50 px-3 py-2 text-amber-950 sm:px-6"
        >
          <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-semibold">
              <WifiOff className="h-4 w-4 shrink-0 text-amber-800" aria-hidden="true" />
              <span>
                Backend offline — cached schedule active. Start FastAPI on port 8000 for
                live voice &amp; safety logging.
              </span>
            </div>
            <button
              type="button"
              onClick={handleRetryConnection}
              className="inline-flex items-center gap-1.5 rounded-lg border border-amber-700 bg-white px-3 py-1 text-xs font-bold text-amber-950 hover:bg-amber-100"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Retry</span>
            </button>
          </div>
        </div>
      )}

      {lastError && connectionStatus !== "offline" && (
        <div
          role="status"
          data-testid="session-notice-banner"
          className="border-b border-rose-200 bg-rose-50 px-3 py-2 text-sm font-medium text-rose-900 sm:px-6"
        >
          <div className="mx-auto max-w-7xl">{lastError}</div>
        </div>
      )}

      {/* Mobile PWA 3-Tab Switcher (< 1024px) */}
      <nav
        aria-label="Mobile View Switcher"
        className="border-b border-slate-200 bg-white px-3 py-2 lg:hidden"
      >
        <div role="tablist" aria-label="Mobile sections" className="grid grid-cols-3 gap-2">
          <button
            type="button"
            role="tab"
            id="mobile-tab-speak"
            aria-selected={mobileTab === "speak"}
            onClick={() => handleSelectMobileTab("speak")}
            className={`inline-flex min-h-[48px] items-center justify-center gap-1.5 rounded-xl px-2 py-2 text-sm font-bold transition ${
              mobileTab === "speak"
                ? "bg-emerald-700 text-white shadow-sm"
                : "bg-slate-100 text-slate-800 hover:bg-slate-200"
            }`}
          >
            <Mic className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>Speak</span>
          </button>

          <button
            type="button"
            role="tab"
            id="mobile-tab-family"
            aria-selected={mobileTab === "family"}
            onClick={() => handleSelectMobileTab("family")}
            className={`inline-flex min-h-[48px] items-center justify-center gap-1.5 rounded-xl px-2 py-2 text-sm font-bold transition ${
              mobileTab === "family"
                ? "bg-slate-900 text-white shadow-sm"
                : "bg-slate-100 text-slate-800 hover:bg-slate-200"
            }`}
          >
            <Users className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>Family</span>
          </button>

          <button
            type="button"
            role="tab"
            id="mobile-tab-setup"
            aria-selected={mobileTab === "setup"}
            onClick={() => handleSelectMobileTab("setup")}
            className={`inline-flex min-h-[48px] items-center justify-center gap-1.5 rounded-xl px-2 py-2 text-sm font-bold transition ${
              mobileTab === "setup"
                ? "bg-slate-900 text-white shadow-sm"
                : "bg-slate-100 text-slate-800 hover:bg-slate-200"
            }`}
          >
            <Hospital className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>Setup</span>
          </button>
        </div>
      </nav>

      {/* Main Responsive Split-Screen / Single-Column PWA Layout */}
      <main className="mx-auto max-w-7xl px-3 py-4 sm:px-6 sm:py-6">
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-[420px_minmax(0,1fr)] lg:items-start">
          {/* Left Column (~420px Phone Frame): Parent Voice Companion */}
          <section
            aria-label="Parent Voice Companion"
            className={`${
              mobileTab === "speak" ? "block" : "hidden lg:block"
            } overflow-hidden rounded-3xl border-4 border-slate-900 bg-white shadow-xl`}
          >
            <div className="flex items-center justify-between border-b border-slate-200 bg-slate-900 px-5 py-3.5 text-white">
              <h2 className="text-xl font-extrabold tracking-tight">
                👴 Parent Voice Companion
              </h2>
              <span className="rounded-full bg-emerald-700 px-2.5 py-0.5 text-xs font-bold">
                Senior UI
              </span>
            </div>
            {patientView}
          </section>

          {/* Right Column: Tabbed Judge & Caregiver Inspector */}
          <section
            aria-label="Judge and Caregiver Workspace"
            className={`${
              mobileTab !== "speak" ? "flex" : "hidden lg:flex"
            } min-w-0 flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm`}
          >
            {/* Desktop Judge Inspector Tabs (>= 1024px) */}
            <div
              role="tablist"
              aria-label="Judge Inspector Tabs"
              className="hidden border-b border-slate-200 bg-slate-50 p-2 lg:flex lg:gap-2"
            >
              <button
                type="button"
                role="tab"
                id="desktop-tab-caregiver"
                aria-selected={inspectorTab === "caregiver"}
                aria-controls="inspector-panel-caregiver"
                onClick={() => handleSelectDesktopTab("caregiver")}
                className={`flex-1 rounded-xl px-4 py-2.5 text-left text-sm font-bold transition ${
                  inspectorTab === "caregiver"
                    ? "bg-white text-slate-950 shadow-sm ring-1 ring-slate-200"
                    : "text-slate-600 hover:bg-slate-200/60 hover:text-slate-950"
                }`}
              >
                👨‍👩‍👧 Caregiver Live Dashboard
              </button>

              <button
                type="button"
                role="tab"
                id="desktop-tab-setup"
                aria-selected={inspectorTab === "setup"}
                aria-controls="inspector-panel-setup"
                onClick={() => handleSelectDesktopTab("setup")}
                className={`flex-1 rounded-xl px-4 py-2.5 text-left text-sm font-bold transition ${
                  inspectorTab === "setup"
                    ? "bg-white text-slate-950 shadow-sm ring-1 ring-slate-200"
                    : "text-slate-600 hover:bg-slate-200/60 hover:text-slate-950"
                }`}
              >
                🏥 Discharge Plan Setup
              </button>
            </div>

            <div className="p-4 sm:p-6">
              {inspectorTab === "caregiver" ? (
                <div
                  role="tabpanel"
                  id="inspector-panel-caregiver"
                  aria-labelledby="desktop-tab-caregiver"
                >
                  {caregiverView}
                </div>
              ) : (
                <div
                  role="tabpanel"
                  id="inspector-panel-setup"
                  aria-labelledby="desktop-tab-setup"
                >
                  {setupView}
                </div>
              )}
            </div>
          </section>
        </div>
      </main>
    </div>
  );
}
