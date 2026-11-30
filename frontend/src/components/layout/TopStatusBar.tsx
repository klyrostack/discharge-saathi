import { CheckCircle2, HeartPulse, Languages, Loader2, PhoneCall, WifiOff } from "lucide-react";
import type { ConnectionStatus } from "../../hooks/useCareSession";
import type { LanguageMode, PatientRead } from "../../types/care";

const LANGUAGE_LABELS: Record<LanguageMode, string> = {
  auto: "Auto (Multi)",
  hinglish: "Hinglish",
  urdu: "Urdu",
  hindi: "Hindi",
  english: "English",
};

export interface TopStatusBarProps {
  patient: PatientRead | null;
  connectionStatus: ConnectionStatus;
  preferredLanguage: LanguageMode;
  onRetryConnection?: () => void;
}

export function TopStatusBar({
  patient,
  connectionStatus,
  preferredLanguage,
  onRetryConnection,
}: TopStatusBarProps) {
  const patientLabel = patient
    ? `${patient.display_name}, ${patient.age}`
    : "Ramesh Sharma, 68";

  return (
    <header className="sticky top-0 z-30 border-b border-slate-200 bg-slate-950 text-white shadow-sm">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-2 px-3 py-2.5 sm:px-6">
        <div className="flex min-w-0 items-center gap-2.5">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-emerald-700 text-white">
            <HeartPulse className="h-5 w-5" aria-hidden="true" />
          </div>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-base font-bold tracking-tight sm:text-lg">
                DischargeSaathi
              </span>
              <span
                data-testid="active-patient-badge"
                className="truncate rounded-full bg-slate-800 px-2.5 py-0.5 text-xs font-semibold text-emerald-200 sm:text-sm"
              >
                {patientLabel}
              </span>
            </div>
            <p className="hidden text-xs text-slate-300 sm:block">
              Deterministic Post-Discharge Medication &amp; Vital Safety Guard
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span
            data-testid="language-status-badge"
            className="inline-flex items-center gap-1.5 rounded-full border border-slate-700 bg-slate-900 px-2.5 py-1 text-xs font-semibold text-slate-100"
          >
            <Languages className="h-3.5 w-3.5 text-emerald-400" aria-hidden="true" />
            <span>{LANGUAGE_LABELS[preferredLanguage]}</span>
          </span>

          {connectionStatus === "connected" && (
            <span
              data-testid="health-status-pill"
              className="inline-flex items-center gap-1.5 rounded-full bg-emerald-700 px-2.5 py-1 text-xs font-semibold text-white"
            >
              <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
              <span>API Connected</span>
            </span>
          )}

          {connectionStatus === "checking" && (
            <span
              data-testid="health-status-pill"
              className="inline-flex items-center gap-1.5 rounded-full bg-slate-700 px-2.5 py-1 text-xs font-semibold text-slate-100"
            >
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              <span>Checking API</span>
            </span>
          )}

          {connectionStatus === "offline" && (
            <button
              type="button"
              onClick={onRetryConnection}
              data-testid="health-status-pill"
              className="inline-flex items-center gap-1.5 rounded-full bg-amber-600 px-2.5 py-1 text-xs font-bold text-slate-950 transition hover:bg-amber-500"
              title="Tap to retry backend health check"
            >
              <WifiOff className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Offline</span>
            </button>
          )}

          <a
            href="tel:108"
            aria-label="Dial 108 Emergency SOS"
            className="inline-flex min-h-[40px] items-center gap-1.5 rounded-full bg-rose-700 px-3.5 py-1.5 text-xs font-extrabold tracking-wide text-white shadow-sm transition hover:bg-rose-600 sm:text-sm"
          >
            <PhoneCall className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>108 SOS</span>
          </a>
        </div>
      </div>
    </header>
  );
}
