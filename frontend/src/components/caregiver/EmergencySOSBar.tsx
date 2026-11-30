import { OctagonAlert, PhoneCall, ShieldAlert, Siren } from "lucide-react";
import type { AlertEventRead, VoiceTurnResponse } from "../../types/care";

export interface EmergencySOSBarProps {
  caregiverName: string;
  caregiverPhoneMasked: string;
  alerts: AlertEventRead[];
  latestVoiceTurn: VoiceTurnResponse | null;
}

/**
 * Surfaces caregiver alert dispatch status whenever a RED_FLAG emergency or
 * DOUBLE_DOSE_BLOCKED event occurs, paired with a quick 108 SOS action.
 */
export function EmergencySOSBar({
  caregiverName,
  caregiverPhoneMasked,
  alerts,
  latestVoiceTurn,
}: EmergencySOSBarProps) {
  const criticalTurn =
    latestVoiceTurn?.safety_decision.verdict_code === "VITAL_CRITICAL_RED_FLAG" ||
    latestVoiceTurn?.safety_decision.call_108 === true;
  const blockedTurn =
    latestVoiceTurn?.safety_decision.verdict_code === "BLOCK_DOUBLE_DOSE";

  const latestCriticalAlert = alerts.find(
    (a) => a.severity === "critical" || a.alert_type === "vital_red_flag",
  );
  const latestBlockedAlert = alerts.find(
    (a) => a.alert_type === "double_dose_blocked",
  );

  if (!criticalTurn && !blockedTurn && !latestCriticalAlert && !latestBlockedAlert) {
    return null;
  }

  const isCritical = criticalTurn || Boolean(latestCriticalAlert);
  const bannerSummary = isCritical
    ? latestVoiceTurn?.caregiver_summary_en ||
      latestCriticalAlert?.summary_en ||
      "Critical red-flag symptom or SpO2 reading reported."
    : latestVoiceTurn?.caregiver_summary_en ||
      latestBlockedAlert?.summary_en ||
      "Repeat medication attempt automatically blocked by Safety Engine.";

  return (
    <div
      role="alert"
      data-testid="caregiver-sos-bar"
      className={`rounded-xl border-2 p-3.5 ${
        isCritical
          ? "border-rose-700 bg-rose-100 text-rose-950"
          : "border-amber-600 bg-amber-50 text-amber-950"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-start gap-2.5">
          {isCritical ? (
            <Siren className="mt-0.5 h-5 w-5 shrink-0 animate-pulse text-rose-800" aria-hidden="true" />
          ) : (
            <OctagonAlert className="mt-0.5 h-5 w-5 shrink-0 text-amber-800" aria-hidden="true" />
          )}
          <div>
            <p className="flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wide">
              <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
              <span>
                Caregiver Alert Dispatched to {caregiverName} ({caregiverPhoneMasked})
              </span>
            </p>
            <p className="mt-0.5 text-sm font-bold">{bannerSummary}</p>
          </div>
        </div>

        {isCritical && (
          <a
            href="tel:108"
            className="inline-flex min-h-[40px] items-center gap-1.5 rounded-xl bg-rose-700 px-3.5 py-2 text-xs font-extrabold text-white shadow-sm hover:bg-rose-800"
          >
            <PhoneCall className="h-4 w-4" aria-hidden="true" />
            <span>Emergency 108</span>
          </a>
        )}
      </div>
    </div>
  );
}
