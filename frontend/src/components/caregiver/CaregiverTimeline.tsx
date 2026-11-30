import { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  OctagonAlert,
  Siren,
} from "lucide-react";
import type { AlertEventRead } from "../../types/care";

export type TimelineFilter = "all" | "alerts" | "medicines";

export interface CaregiverTimelineProps {
  alerts: AlertEventRead[];
}

export function formatIstTimestamp(isoString: string): string {
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) {
    return "Today IST";
  }
  try {
    return new Intl.DateTimeFormat("en-IN", {
      timeZone: "Asia/Kolkata",
      hour: "2-digit",
      minute: "2-digit",
      hour12: true,
    }).format(parsed);
  } catch {
    return parsed.toISOString().slice(11, 16);
  }
}

function filterEvents(
  alerts: AlertEventRead[],
  filter: TimelineFilter,
): AlertEventRead[] {
  if (filter === "all") {
    return alerts;
  }
  if (filter === "alerts") {
    return alerts.filter(
      (a) =>
        a.severity !== "info" ||
        a.alert_type === "double_dose_blocked" ||
        a.alert_type === "vital_red_flag" ||
        a.alert_type === "unknown_drug",
    );
  }
  return alerts.filter(
    (a) =>
      a.alert_type === "dose_taken" || a.alert_type === "double_dose_blocked",
  );
}

function TimelineBadge({ alert }: { alert: AlertEventRead }) {
  if (alert.alert_type === "vital_red_flag" || alert.severity === "critical") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-rose-700 px-2 py-0.5 text-xs font-extrabold text-white">
        <Siren className="h-3.5 w-3.5" aria-hidden="true" />
        <span>🚨 RED FLAG</span>
      </span>
    );
  }
  if (alert.alert_type === "double_dose_blocked") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2 py-0.5 text-xs font-extrabold text-rose-950">
        <OctagonAlert className="h-3.5 w-3.5 text-rose-700" aria-hidden="true" />
        <span>⛔ BLOCKED</span>
      </span>
    );
  }
  if (alert.alert_type === "unknown_drug" || alert.severity === "warning") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-xs font-extrabold text-amber-950">
        <AlertTriangle className="h-3.5 w-3.5 text-amber-700" aria-hidden="true" />
        <span>⚠️ WARNING</span>
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2 py-0.5 text-xs font-extrabold text-emerald-950">
      <CheckCircle2 className="h-3.5 w-3.5 text-emerald-700" aria-hidden="true" />
      <span>✅ LOGGED</span>
    </span>
  );
}

/**
 * Chronological English caregiver event timeline with IST timestamps and
 * accessible category filter pills (`All` | `Alerts Only` | `Medicines`).
 */
export function CaregiverTimeline({ alerts }: CaregiverTimelineProps) {
  const [filter, setFilter] = useState<TimelineFilter>("all");
  const visibleEvents = filterEvents(alerts, filter);

  return (
    <section
      aria-label="Caregiver Live English Timeline"
      data-testid="caregiver-timeline"
      className="flex flex-col gap-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-sm font-bold uppercase tracking-wide text-slate-700">
          Caregiver Live English Timeline ({visibleEvents.length})
        </h4>

        <div role="tablist" aria-label="Timeline Filter" className="flex gap-1.5">
          {(
            [
              { id: "all", label: "All" },
              { id: "alerts", label: "Alerts Only" },
              { id: "medicines", label: "Medicines" },
            ] as const
          ).map((tab) => {
            const active = filter === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={active}
                data-testid={`timeline-filter-${tab.id}`}
                onClick={() => setFilter(tab.id)}
                className={`rounded-lg px-2.5 py-1 text-xs font-bold transition ${
                  active
                    ? "bg-slate-900 text-white"
                    : "border border-slate-300 bg-white text-slate-700 hover:bg-slate-100"
                }`}
              >
                {tab.label}
              </button>
            );
          })}
        </div>
      </div>

      {visibleEvents.length === 0 ? (
        <p
          data-testid="timeline-empty-state"
          className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm text-slate-700"
        >
          No events match this filter yet. Parent voice questions, blocked attempts, and
          vital alerts appear here in English automatically.
        </p>
      ) : (
        <ul className="flex flex-col gap-2">
          {visibleEvents.slice(0, 10).map((alert) => {
            const isCritical =
              alert.severity === "critical" || alert.alert_type === "vital_red_flag";
            const isBlocked = alert.alert_type === "double_dose_blocked";
            return (
              <li
                key={alert.id}
                data-testid="timeline-event-row"
                className={`rounded-xl border p-3 ${
                  isCritical
                    ? "border-rose-400 bg-rose-50 text-rose-950"
                    : isBlocked
                      ? "border-rose-300 bg-rose-50/70 text-rose-950"
                      : alert.severity === "warning"
                        ? "border-amber-300 bg-amber-50 text-amber-950"
                        : "border-emerald-200 bg-emerald-50/60 text-emerald-950"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <TimelineBadge alert={alert} />
                    <span className="text-xs font-bold text-slate-700">
                      {formatIstTimestamp(alert.created_at)} IST
                    </span>
                  </div>
                  {alert.whatsapp_dispatched && (
                    <span className="rounded-full bg-white px-2 py-0.5 text-xs font-semibold text-slate-800 ring-1 ring-slate-200">
                      WhatsApp Alert Queued
                    </span>
                  )}
                </div>
                <p className="mt-1.5 text-sm font-semibold">{alert.summary_en}</p>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
