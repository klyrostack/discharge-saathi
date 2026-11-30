import { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Loader2,
  ShieldCheck,
  Trash2,
  X,
} from "lucide-react";
import { upsertCarePlan } from "../../api/client";
import type {
  DashboardSnapshot,
  DoseSlot,
  FoodInstruction,
  ParsedDeviceRule,
  ParsedDischargePlan,
  ParsedMedication,
} from "../../types/care";

const DOSE_WINDOW_OPTIONS: ReadonlyArray<{ slot: DoseSlot; label: string }> = [
  { slot: "morning", label: "Morning (06:00–11:00)" },
  { slot: "afternoon", label: "Afternoon (12:00–16:00)" },
  { slot: "night", label: "Night (19:00–23:00)" },
  { slot: "sos", label: "SOS" },
];

const FOOD_OPTIONS: ReadonlyArray<{ value: FoodInstruction; label: string }> = [
  { value: "before_meal", label: "Before Meal" },
  { value: "after_meal", label: "After Meal" },
  { value: "bedtime", label: "Bedtime" },
  { value: "anytime", label: "Anytime" },
];

export interface CarePlanPreviewProps {
  parsedPlan: ParsedDischargePlan;
  patientId: string;
  onSaved: (snapshot: DashboardSnapshot) => void;
  onDiscard: () => void;
}

/**
 * Editable human-in-the-loop review table for extracted medications, equipment
 * thresholds, and red-flag symptoms before persisting to FastAPI.
 */
export function CarePlanPreview({
  parsedPlan,
  patientId,
  onSaved,
  onDiscard,
}: CarePlanPreviewProps) {
  const [medications, setMedications] = useState<ParsedMedication[]>(
    () => parsedPlan.medications,
  );
  const [deviceRules] = useState<ParsedDeviceRule[]>(() => parsedPlan.device_rules);
  const [redFlags, setRedFlags] = useState<string[]>(
    () => parsedPlan.red_flag_symptoms,
  );
  const [isSaving, setIsSaving] = useState<boolean>(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  const toggleSlot = (medIndex: number, slot: DoseSlot) => {
    setMedications((prev) =>
      prev.map((med, idx) => {
        if (idx !== medIndex) {
          return med;
        }
        const exists = med.dose_slots.includes(slot);
        if (exists && med.dose_slots.length === 1) {
          return med;
        }
        const nextSlots = exists
          ? med.dose_slots.filter((s) => s !== slot)
          : [...med.dose_slots, slot];
        return { ...med, dose_slots: nextSlots.slice(0, 4) };
      }),
    );
  };

  const updateFoodInstruction = (medIndex: number, food: FoodInstruction) => {
    setMedications((prev) =>
      prev.map((med, idx) =>
        idx === medIndex ? { ...med, food_instruction: food } : med,
      ),
    );
  };

  const updateIntervalHours = (medIndex: number, value: number) => {
    const clamped = Number.isFinite(value)
      ? Math.max(1, Math.min(168, value))
      : 12;
    setMedications((prev) =>
      prev.map((med, idx) =>
        idx === medIndex ? { ...med, min_interval_hours: clamped } : med,
      ),
    );
  };

  const removeMedicationRow = (medIndex: number) => {
    setMedications((prev) => prev.filter((_, idx) => idx !== medIndex));
  };

  const removeRedFlag = (symptom: string) => {
    setRedFlags((prev) => prev.filter((item) => item !== symptom));
  };

  const handleSaveAndActivate = async () => {
    if (medications.length === 0) {
      setSaveError("At least one verified medication is required before activating.");
      return;
    }

    setSaveError(null);
    setIsSaving(true);

    try {
      const todayIso = new Date().toISOString().slice(0, 10);
      const snapshot = await upsertCarePlan(patientId, {
        discharge_date: todayIso,
        hospital_note_summary: parsedPlan.condition_summary,
        source_type: "uploaded_discharge",
        red_flag_symptoms: redFlags,
        medications: medications.map((med) => ({
          drug_name: med.drug_name,
          generic_name: med.generic_name,
          aliases: med.aliases,
          visual_description: med.visual_description,
          dose_slots: med.dose_slots,
          food_instruction: med.food_instruction,
          min_interval_hours: med.min_interval_hours,
          dosage_text: med.dosage_text,
          purpose_simple: med.purpose_simple,
        })),
        devices: deviceRules.map((dev) => ({
          device_name: dev.device_name,
          aliases: dev.aliases,
          normal_range_text: dev.normal_range_text,
          warning_threshold: dev.warning_threshold,
          critical_threshold: dev.critical_threshold,
          action_instruction_en: dev.action_instruction_en,
          action_instruction_hinglish: dev.action_instruction_hinglish,
        })),
      });
      onSaved(snapshot);
    } catch (caught) {
      setSaveError(
        caught instanceof Error
          ? caught.message
          : "Care plan save karne mein dikkat aayi.",
      );
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <section
      aria-label="Care Plan Preview & Confirmation"
      data-testid="care-plan-preview"
      className="flex flex-col gap-4 rounded-xl border-2 border-emerald-700 bg-white p-4 shadow-sm"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-500 bg-amber-50 px-3 py-1 text-xs font-bold text-amber-950">
            <ShieldCheck className="h-4 w-4 text-amber-700" aria-hidden="true" />
            <span>
              Always verify extracted discharge rules before saving — AI never alters
              saved dosages.
            </span>
          </span>
          <h3 className="mt-2 text-base font-bold text-slate-950">
            Extracted Care Plan ({parsedPlan.patient_name || "Patient"})
          </h3>
          <p className="text-sm text-slate-700">{parsedPlan.condition_summary}</p>
        </div>

        <button
          type="button"
          onClick={onDiscard}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-100"
        >
          <X className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Discard</span>
        </button>
      </div>

      {/* Medications Table */}
      <div className="flex flex-col gap-3">
        <h4 className="text-sm font-bold uppercase tracking-wide text-slate-700">
          Extracted Medications ({medications.length})
        </h4>
        {medications.map((med, idx) => (
          <div
            key={`${med.drug_name}-${idx}`}
            data-testid={`preview-med-row-${idx}`}
            className="rounded-xl border border-slate-200 bg-slate-50 p-3.5"
          >
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-bold text-slate-950">{med.drug_name}</span>
                  <span className="text-xs font-medium text-slate-600">
                    ({med.generic_name} • {med.dosage_text})
                  </span>
                  {med.needs_verification && (
                    <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-bold text-amber-950">
                      Verify Dose
                    </span>
                  )}
                </div>
                <p className="mt-0.5 text-xs text-slate-700">
                  Visual Cue: {med.visual_description}
                </p>
                <p className="mt-1 rounded bg-white px-2 py-1 text-xs italic text-slate-700">
                  Source Quote: &ldquo;{med.source_quote}&rdquo;
                </p>
              </div>

              <button
                type="button"
                onClick={() => removeMedicationRow(idx)}
                data-testid={`remove-med-row-${idx}`}
                aria-label={`Remove ${med.drug_name}`}
                className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-white px-2.5 py-1 text-xs font-bold text-rose-700 hover:bg-rose-50"
              >
                <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Remove</span>
              </button>
            </div>

            <div className="mt-3 flex flex-wrap items-center gap-3">
              <div className="flex flex-wrap gap-1.5" role="group" aria-label={`Dose windows for ${med.drug_name}`}>
                {DOSE_WINDOW_OPTIONS.map((opt) => {
                  const active = med.dose_slots.includes(opt.slot);
                  return (
                    <button
                      key={opt.slot}
                      type="button"
                      onClick={() => toggleSlot(idx, opt.slot)}
                      aria-pressed={active}
                      className={`rounded-lg border px-2.5 py-1 text-xs font-bold transition ${
                        active
                          ? "border-emerald-700 bg-emerald-700 text-white"
                          : "border-slate-300 bg-white text-slate-700 hover:bg-slate-100"
                      }`}
                    >
                      {opt.label}
                    </button>
                  );
                })}
              </div>

              <label className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-800">
                <span>Food:</span>
                <select
                  value={med.food_instruction}
                  onChange={(e) =>
                    updateFoodInstruction(idx, e.target.value as FoodInstruction)
                  }
                  className="rounded-lg border border-slate-300 bg-white px-2 py-1 text-xs font-semibold text-slate-900"
                >
                  {FOOD_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </label>

              <label className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-800">
                <span>Min Interval (hrs):</span>
                <input
                  type="number"
                  min={1}
                  max={168}
                  value={med.min_interval_hours}
                  onChange={(e) =>
                    updateIntervalHours(idx, Number(e.target.value))
                  }
                  className="w-16 rounded-lg border border-slate-300 bg-white px-2 py-1 text-xs font-semibold text-slate-900"
                />
              </label>
            </div>
          </div>
        ))}
      </div>

      {/* Home Equipment Rules */}
      {deviceRules.length > 0 && (
        <div>
          <h4 className="text-sm font-bold uppercase tracking-wide text-slate-700">
            Home Equipment Rules ({deviceRules.length})
          </h4>
          <ul className="mt-2 flex flex-col gap-2">
            {deviceRules.map((dev, idx) => (
              <li
                key={`${dev.device_name}-${idx}`}
                className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-sm"
              >
                <p className="font-bold text-slate-950">
                  {dev.device_name} — {dev.normal_range_text}
                </p>
                <p className="mt-0.5 text-xs text-slate-700">
                  {dev.action_instruction_en}
                </p>
                {dev.source_quote && (
                  <p className="mt-1 text-xs italic text-slate-600">
                    Source: &ldquo;{dev.source_quote}&rdquo;
                  </p>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Red Flag Symptoms */}
      {redFlags.length > 0 && (
        <div>
          <h4 className="text-sm font-bold uppercase tracking-wide text-slate-700">
            Red-Flag Symptoms ({redFlags.length})
          </h4>
          <div className="mt-2 flex flex-wrap gap-2">
            {redFlags.map((symptom) => (
              <button
                key={symptom}
                type="button"
                onClick={() => removeRedFlag(symptom)}
                title="Click to remove symptom"
                className="inline-flex items-center gap-1 rounded-full border border-rose-300 bg-rose-50 px-3 py-1 text-xs font-bold text-rose-950 hover:bg-rose-100"
              >
                <span>{symptom}</span>
                <X className="h-3 w-3" aria-hidden="true" />
              </button>
            ))}
          </div>
        </div>
      )}

      {saveError && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-xl border border-rose-300 bg-rose-50 p-3 text-sm font-medium text-rose-950"
        >
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-700" aria-hidden="true" />
          <span>{saveError}</span>
        </div>
      )}

      <button
        type="button"
        disabled={isSaving}
        onClick={() => void handleSaveAndActivate()}
        data-testid="activate-care-plan-btn"
        className="inline-flex min-h-[48px] w-full items-center justify-center gap-2 rounded-xl bg-emerald-700 px-5 py-3 text-sm font-extrabold text-white shadow-sm transition hover:bg-emerald-800 disabled:opacity-60"
      >
        {isSaving ? (
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
        ) : (
          <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
        )}
        <span>{isSaving ? "Saving Care Plan..." : "Save & Activate Care Plan"}</span>
      </button>
    </section>
  );
}
