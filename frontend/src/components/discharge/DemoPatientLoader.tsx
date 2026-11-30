import { useState } from "react";
import { Check, CheckCircle2, Languages, RotateCcw, UserCheck } from "lucide-react";
import type { LanguageMode } from "../../types/care";

const LANGUAGE_OPTIONS: ReadonlyArray<{
  value: LanguageMode;
  label: string;
  hint: string;
}> = [
  { value: "auto", label: "Auto-Detect", hint: "Automatic multilingual detection" },
  { value: "hinglish", label: "Hinglish / Urdu-English (50/50)", hint: "Natural Indian mix" },
  { value: "hindi", label: "Hindi", hint: "Devanagari Hindi" },
  { value: "urdu", label: "Urdu", hint: "Conversational / Nastaliq Urdu" },
  { value: "english", label: "English", hint: "Clear Indian English" },
];

export interface DemoPatientLoaderProps {
  preferredLanguage: LanguageMode;
  onChangeLanguage: (language: LanguageMode) => void;
  isLoading: boolean;
  isResetting: boolean;
  activePatientName?: string | null;
  onLoadDemoPatient: () => Promise<boolean>;
  onResetDemoDoses: () => Promise<boolean>;
}

/**
 * 1-Click Judge & Nurse Onboarding panel for loading Ramesh Sharma, 68,
 * resetting today's seeded dose logs, and switching spoken language mode.
 */
export function DemoPatientLoader({
  preferredLanguage,
  onChangeLanguage,
  isLoading,
  isResetting,
  activePatientName,
  onLoadDemoPatient,
  onResetDemoDoses,
}: DemoPatientLoaderProps) {
  const [actionNotice, setActionNotice] = useState<{
    ok: boolean;
    text: string;
  } | null>(null);

  const handleLoadDemo = async () => {
    setActionNotice(null);
    const ok = await onLoadDemoPatient();
    setActionNotice(
      ok
        ? { ok: true, text: "Loaded sample patient: Ramesh Sharma, 68." }
        : { ok: false, text: "Could not reach backend to reload Ramesh Sharma." },
    );
  };

  const handleResetDoses = async () => {
    setActionNotice(null);
    const ok = await onResetDemoDoses();
    setActionNotice(
      ok
        ? {
            ok: true,
            text: "Today's doses reset cleanly (08:10 AM Telma-H taken baseline restored).",
          }
        : { ok: false, text: "Could not reset demo doses while backend is offline." },
    );
  };

  return (
    <div className="flex flex-col gap-4">
      <section
        aria-label="1-Click Demo Patient Onboarding"
        className="rounded-xl border border-slate-200 bg-white p-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-base font-bold text-slate-950">
              1-Click Demo Patient &amp; Session Reset
            </h3>
            <p className="mt-0.5 text-sm text-slate-700">
              Active: <strong>{activePatientName || "Ramesh Sharma"}</strong> • Restores
              8:10 AM IST Telma-H dose for instant double-dose testing.
            </p>
          </div>
        </div>

        <div className="mt-3 flex flex-wrap gap-2.5">
          <button
            type="button"
            disabled={isLoading || isResetting}
            onClick={() => void handleLoadDemo()}
            data-testid="load-demo-patient-btn"
            className="inline-flex min-h-[44px] items-center gap-2 rounded-xl bg-emerald-700 px-4 py-2 text-sm font-bold text-white shadow-sm transition hover:bg-emerald-800 disabled:opacity-60"
          >
            <UserCheck className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>
              {isLoading
                ? "Loading Demo Patient..."
                : "Load Sample Discharge Patient (Ramesh Sharma, 68)"}
            </span>
          </button>

          <button
            type="button"
            disabled={isLoading || isResetting}
            onClick={() => void handleResetDoses()}
            data-testid="reset-demo-doses-btn"
            className="inline-flex min-h-[44px] items-center gap-2 rounded-xl bg-slate-900 px-4 py-2 text-sm font-bold text-white shadow-sm transition hover:bg-slate-800 disabled:opacity-60"
          >
            <RotateCcw
              className={`h-4 w-4 shrink-0 ${isResetting ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            <span>{isResetting ? "Resetting..." : "Reset Today's Doses"}</span>
          </button>
        </div>

        {actionNotice && (
          <p
            role={actionNotice.ok ? "status" : "alert"}
            data-testid="demo-loader-status"
            className={`mt-3 inline-flex items-center gap-2 rounded-lg border px-3 py-1.5 text-xs font-semibold ${
              actionNotice.ok
                ? "border-emerald-200 bg-emerald-50 text-emerald-950"
                : "border-rose-300 bg-rose-50 text-rose-950"
            }`}
          >
            <CheckCircle2
              className={`h-4 w-4 ${actionNotice.ok ? "text-emerald-700" : "text-rose-700"}`}
              aria-hidden="true"
            />
            <span>{actionNotice.text}</span>
          </p>
        )}
      </section>

      <section
        aria-label="Voice Language Setting"
        className="rounded-xl border border-slate-200 bg-slate-50 p-4"
      >
        <div className="flex items-center gap-2 text-slate-950">
          <Languages className="h-5 w-5 text-emerald-700" aria-hidden="true" />
          <h3 className="text-base font-bold">Spoken Language Mode</h3>
        </div>
        <p className="mt-1 text-sm text-slate-700">
          Choose preferred language mode (synced with Parent Voice Console &amp; header).
        </p>

        <div
          role="radiogroup"
          aria-label="Spoken Language Selector"
          className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3"
        >
          {LANGUAGE_OPTIONS.map((option) => {
            const isSelected = preferredLanguage === option.value;
            return (
              <button
                key={option.value}
                type="button"
                role="radio"
                aria-checked={isSelected}
                onClick={() => onChangeLanguage(option.value)}
                className={`flex flex-col items-start rounded-xl border p-3 text-left transition ${
                  isSelected
                    ? "border-emerald-700 bg-emerald-50 text-emerald-950 ring-2 ring-emerald-700/20"
                    : "border-slate-200 bg-white text-slate-900 hover:bg-slate-100"
                }`}
              >
                <div className="flex w-full items-center justify-between gap-1">
                  <span className="text-sm font-bold">{option.label}</span>
                  {isSelected && (
                    <Check className="h-4 w-4 shrink-0 text-emerald-700" aria-hidden="true" />
                  )}
                </div>
                <span className="mt-0.5 text-xs text-slate-600">{option.hint}</span>
              </button>
            );
          })}
        </div>
      </section>
    </div>
  );
}
