import { RefreshCw } from "lucide-react";
import type { DashboardSnapshot, VoiceTurnResponse } from "../../types/care";
import { CaregiverTimeline } from "./CaregiverTimeline";
import { EmergencySOSBar } from "./EmergencySOSBar";
import { MedicationScheduleStatus } from "./MedicationScheduleStatus";
import { VoiceEngineTrace } from "./VoiceEngineTrace";
import { WhatsAppShareCard } from "./WhatsAppShareCard";

export interface CaregiverOverviewPanelProps {
  dashboard: DashboardSnapshot | null;
  latestVoiceTurn?: VoiceTurnResponse | null;
  isLoading: boolean;
  onRefresh: () => void;
}

/**
 * Full real-time English Caregiver Dashboard combining alert dispatch bar,
 * VoiceEngineTrace, prescribed dose schedule, English event timeline, and
 * 1-tap WhatsApp summary.
 */
export function CaregiverOverviewPanel({
  dashboard,
  latestVoiceTurn = null,
  isLoading,
  onRefresh,
}: CaregiverOverviewPanelProps) {
  if (!dashboard) {
    return (
      <div className="flex flex-col items-start gap-3 rounded-xl border border-slate-200 bg-slate-50 p-5">
        <h3 className="text-base font-bold text-slate-900">
          {isLoading ? "Loading Caregiver Timeline..." : "No Live Snapshot Loaded Yet"}
        </h3>
        <p className="text-sm text-slate-700">
          Connect to the FastAPI backend on port 8000 to view real-time dose logs,
          red-flag alerts, voice traces, and WhatsApp escalations.
        </p>
        <button
          type="button"
          onClick={onRefresh}
          disabled={isLoading}
          className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2 text-sm font-semibold text-white hover:bg-slate-800 disabled:opacity-60"
        >
          <RefreshCw className={`h-4 w-4 ${isLoading ? "animate-spin" : ""}`} />
          <span>Sync Caregiver Dashboard</span>
        </button>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-5" data-testid="caregiver-dashboard-panel">
      <div className="flex flex-wrap items-start justify-between gap-3 rounded-xl border border-slate-200 bg-slate-50 p-4">
        <div>
          <p className="text-xs font-bold uppercase tracking-wider text-slate-600">
            Patient: {dashboard.patient.display_name}, {dashboard.patient.age}y •
            Caregiver: {dashboard.patient.caregiver_name} (
            {dashboard.patient.caregiver_phone_masked})
          </p>
          <h3 className="mt-1 text-lg font-bold text-slate-950">
            {dashboard.patient.condition_summary}
          </h3>
          {dashboard.active_care_plan && (
            <p className="mt-1 text-sm text-slate-700">
              Discharge Date: {dashboard.active_care_plan.discharge_date}
            </p>
          )}
        </div>
        <button
          type="button"
          onClick={onRefresh}
          disabled={isLoading}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-100 disabled:opacity-60"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${isLoading ? "animate-spin" : ""}`} />
          <span>Refresh</span>
        </button>
      </div>

      <EmergencySOSBar
        caregiverName={dashboard.patient.caregiver_name}
        caregiverPhoneMasked={dashboard.patient.caregiver_phone_masked}
        alerts={dashboard.alerts}
        latestVoiceTurn={latestVoiceTurn}
      />

      <VoiceEngineTrace
        latestVoiceTurn={latestVoiceTurn}
        latestVoiceAudit={dashboard.latest_voice_audit}
      />

      <MedicationScheduleStatus
        schedule={dashboard.medication_schedule}
        deviceRules={dashboard.device_rules}
        currentIstSlot={dashboard.current_ist_slot}
      />

      <CaregiverTimeline alerts={dashboard.alerts} />

      <WhatsAppShareCard dashboard={dashboard} />
    </div>
  );
}
