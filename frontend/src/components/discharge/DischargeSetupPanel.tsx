import { Check, FileUp, Languages, RotateCcw } from "lucide-react";
import type { DashboardSnapshot, LanguageMode } from "../../types/care";

const LANGUAGE_OPTIONS: ReadonlyArray<{
  value: LanguageMode;
  label: string;
  hint: string;
}> = [
  { value: "auto", label: "Auto", hint: "Multilingual code-switching" },
  { value: "hinglish", label: "Hinglish", hint: "Hindi + English mix" },
  { value: "urdu", label: "Urdu", hint: "Nastaliq / conversational Urdu" },
  { value: "hindi", label: "Hindi", hint: "Devanagari Hindi" },
  { value: "english", label: "English", hint: "Clear Indian English" },
];

export interface DischargeSetupPanelProps {
  preferredLanguage: LanguageMode;
  onChangeLanguage: (language: LanguageMode) => void;
  dashboard: DashboardSnapshot | null;
  isResetting: boolean;
  onResetDemo: () => void;
}

export function DischargeSetupPanel({
  preferredLanguage,
  onChangeLanguage,
  dashboard,
  isResetting,
  onResetDemo,
}: DischargeSetupPanelProps) {
  return (
    <div className="flex flex-col gap-5" data-testid="discharge-setup-panel">
      <section aria-label="Voice Language Setting" className="rounded-xl border border-slate-200 bg-slate-50 p-4">
        <div className="flex items-center gap-2 text-slate-950">
          <Languages className="h-5 w-5 text-emerald-700" aria-hidden="true" />
          <h3 className="text-base font-bold">Spoken Language Mode</h3>
        </div>
        <p className="mt-1 text-sm text-slate-700">
          Select the language hint sent to the voice pipeline (also updates the
          header indicator).
        </p>

        <div
          role="radiogroup"
          aria-label="Spoken Language Selector"
          className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3"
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
                    <Check className="h-4 w-4 text-emerald-700" aria-hidden="true" />
                  )}
                </div>
                <span className="mt-0.5 text-xs text-slate-600">{option.hint}</span>
              </button>
            );
          })}
        </div>
      </section>

      <section aria-label="Demo Patient Session Controls" className="rounded-xl border border-slate-200 bg-white p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-base font-bold text-slate-950">
              Active Care Plan Overview
            </h3>
            <p className="mt-0.5 text-sm text-slate-700">
              {dashboard?.active_care_plan
                ? dashboard.active_care_plan.hospital_note_summary
                : "Demo patient (Ramesh Sharma, 68) loads automatically when API is reachable."}
            </p>
          </div>
          <button
            type="button"
            onClick={onResetDemo}
            disabled={isResetting}
            className="inline-flex items-center gap-2 rounded-xl bg-slate-900 px-4 py-2.5 text-sm font-bold text-white transition hover:bg-slate-800 disabled:opacity-60"
          >
            <RotateCcw className={`h-4 w-4 ${isResetting ? "animate-spin" : ""}`} />
            <span>{isResetting ? "Resetting..." : "Reset Demo State"}</span>
          </button>
        </div>

        {dashboard?.active_care_plan &&
          dashboard.active_care_plan.red_flag_symptoms.length > 0 && (
            <div className="mt-3 flex flex-wrap gap-1.5">
              {dashboard.active_care_plan.red_flag_symptoms.map((symptom) => (
                <span
                  key={symptom}
                  className="rounded-full border border-rose-200 bg-rose-50 px-2.5 py-0.5 text-xs font-semibold text-rose-900"
                >
                  Red Flag: {symptom}
                </span>
              ))}
            </div>
          )}
      </section>

      <section className="rounded-xl border-2 border-dashed border-slate-300 bg-slate-50 p-5 text-slate-800">
        <div className="flex items-center gap-2 font-bold text-slate-950">
          <FileUp className="h-5 w-5 text-emerald-700" aria-hidden="true" />
          <span>Hospital Discharge PDF / Photo Upload</span>
        </div>
        <p className="mt-1 text-sm text-slate-700">
          1-Click Sample Profiles and Gemini Vision discharge summary extraction
          activate in Frontend Feature 5.
        </p>
      </section>
    </div>
  );
}
