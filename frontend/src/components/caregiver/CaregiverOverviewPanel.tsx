import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  ExternalLink,
  MessageSquareShare,
  OctagonAlert,
  RefreshCw,
} from "lucide-react";
import type {
  AlertEventRead,
  DashboardSnapshot,
  MedicationScheduleItem,
} from "../../types/care";

export interface CaregiverOverviewPanelProps {
  dashboard: DashboardSnapshot | null;
  isLoading: boolean;
  onRefresh: () => void;
}

function isSafeHttpUrl(url: string): boolean {
  try {
    const parsed = new URL(url);
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}

function ScheduleBadge({ item }: { item: MedicationScheduleItem }) {
  if (item.status === "taken") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-1 text-xs font-bold text-emerald-900">
        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
        <span>Taken {item.taken_at_ist_label ? `(${item.taken_at_ist_label})` : ""}</span>
      </span>
    );
  }
  if (item.status === "due_now") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-1 text-xs font-bold text-amber-950">
        <Clock className="h-3.5 w-3.5" aria-hidden="true" />
        <span>Due Now</span>
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-slate-200 px-2.5 py-1 text-xs font-semibold text-slate-800">
      <Clock className="h-3.5 w-3.5" aria-hidden="true" />
      <span>Upcoming</span>
    </span>
  );
}

function AlertRow({ alert }: { alert: AlertEventRead }) {
  const isCritical = alert.severity === "critical";
  const isWarning = alert.severity === "warning";

  return (
    <li
      className={`rounded-xl border p-3 ${
        isCritical
          ? "border-rose-300 bg-rose-50 text-rose-950"
          : isWarning
            ? "border-amber-300 bg-amber-50 text-amber-950"
            : "border-emerald-200 bg-emerald-50 text-emerald-950"
      }`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wide">
          {isCritical ? (
            <OctagonAlert className="h-4 w-4 text-rose-700" aria-hidden="true" />
          ) : isWarning ? (
            <AlertTriangle className="h-4 w-4 text-amber-700" aria-hidden="true" />
          ) : (
            <CheckCircle2 className="h-4 w-4 text-emerald-700" aria-hidden="true" />
          )}
          <span>{alert.alert_type.replaceAll("_", " ")}</span>
        </div>
        {alert.whatsapp_dispatched && (
          <span className="rounded-full bg-white/80 px-2 py-0.5 text-xs font-semibold text-slate-800">
            WhatsApp Brief Ready
          </span>
        )}
      </div>
      <p className="mt-1.5 text-sm font-medium">{alert.summary_en}</p>
    </li>
  );
}

export function CaregiverOverviewPanel({
  dashboard,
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
          red-flag alerts, and WhatsApp escalations.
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
            Active Patient • Caregiver: {dashboard.patient.caregiver_name} (
            {dashboard.patient.caregiver_phone_masked})
          </p>
          <h3 className="mt-1 text-lg font-bold text-slate-950">
            {dashboard.patient.condition_summary}
          </h3>
          {dashboard.active_care_plan && (
            <p className="mt-1 text-sm text-slate-700">
              Discharge Date: {dashboard.active_care_plan.discharge_date} • Current IST
              Slot: <strong className="uppercase">{dashboard.current_ist_slot}</strong>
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

      <section aria-label="Medication Safety Schedule">
        <h4 className="text-sm font-bold uppercase tracking-wide text-slate-700">
          Daily Medication Schedule ({dashboard.medication_schedule.length})
        </h4>
        <div className="mt-2.5 grid gap-2.5">
          {dashboard.medication_schedule.map((item) => (
            <div
              key={item.medication.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white p-3.5"
            >
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-bold text-slate-950">
                    {item.medication.drug_name}
                  </span>
                  <span className="text-xs font-medium text-slate-600">
                    ({item.medication.generic_name})
                  </span>
                </div>
                <p className="mt-0.5 text-sm text-slate-700">
                  {item.medication.dosage_text} •{" "}
                  {item.medication.food_instruction.replaceAll("_", " ")} •{" "}
                  {item.medication.purpose_simple}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {item.blocked_attempt_count > 0 && (
                  <span className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2.5 py-1 text-xs font-bold text-rose-900">
                    <OctagonAlert className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>{item.blocked_attempt_count} Double-Dose Blocked</span>
                  </span>
                )}
                <ScheduleBadge item={item} />
              </div>
            </div>
          ))}
        </div>
      </section>

      <section aria-label="Safety Alerts Feed">
        <h4 className="text-sm font-bold uppercase tracking-wide text-slate-700">
          Caregiver Alerts &amp; Audit Feed ({dashboard.alerts.length})
        </h4>
        {dashboard.alerts.length === 0 ? (
          <p className="mt-2 rounded-xl border border-slate-200 bg-slate-50 p-3 text-sm text-slate-700">
            No alerts recorded yet for today&apos;s discharge schedule.
          </p>
        ) : (
          <ul className="mt-2 flex flex-col gap-2">
            {dashboard.alerts.slice(0, 6).map((alert) => (
              <AlertRow key={alert.id} alert={alert} />
            ))}
          </ul>
        )}
      </section>

      {dashboard.whatsapp_summary && (
        <section
          aria-label="WhatsApp Caregiver Summary"
          className="rounded-xl border border-emerald-200 bg-emerald-50 p-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-emerald-950">
              <MessageSquareShare className="h-4 w-4" aria-hidden="true" />
              <h4 className="text-sm font-bold">
                1-Tap WhatsApp Brief ({dashboard.whatsapp_summary.generated_at_ist})
              </h4>
            </div>
            {isSafeHttpUrl(dashboard.whatsapp_summary.wa_me_url) && (
              <a
                href={dashboard.whatsapp_summary.wa_me_url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-700 px-3 py-1.5 text-xs font-bold text-white hover:bg-emerald-800"
              >
                <span>Open WhatsApp</span>
                <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
              </a>
            )}
          </div>
          <p className="mt-2 whitespace-pre-line text-sm text-emerald-950">
            {dashboard.whatsapp_summary.summary_text}
          </p>
        </section>
      )}
    </div>
  );
}
