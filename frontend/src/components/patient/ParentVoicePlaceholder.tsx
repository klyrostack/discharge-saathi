import { useState } from "react";
import { Camera, CheckCircle2, Clock, Mic, ShieldCheck } from "lucide-react";
import type {
  DashboardSnapshot,
  DoseSlot,
  LanguageMode,
  MedicationScheduleItem,
} from "../../types/care";

export interface ParentVoicePlaceholderProps {
  dashboard: DashboardSnapshot | null;
  preferredLanguage: LanguageMode;
  isLoading: boolean;
}

const GREETING_BY_LANGUAGE: Record<LanguageMode, string> = {
  auto: "Namaste! Dawai ya sehat ke baare mein poochhne ke liye neeche button dabayein.",
  hinglish: "Namaste! Dawai ya sehat ke baare mein poochhne ke liye neeche button dabayein.",
  urdu: "السلام علیکم! دوا یا صحت کے بارے میں پوچھنے کے لیے نیچے بٹن دبائیں۔",
  hindi: "नमस्ते! दवाई या सेहत के बारे में पूछने के लिए नीचे बटन दबाएँ।",
  english: "Hello! Tap the microphone button below to ask about any medicine or vital.",
};

const SLOT_LABELS: Record<DoseSlot, string> = {
  morning: "Morning (Subah)",
  afternoon: "Afternoon (Dopahar)",
  night: "Night (Raat)",
  sos: "SOS (Zaroorat par)",
};

function ScheduleStatusRow({ item }: { item: MedicationScheduleItem }) {
  if (item.status === "taken") {
    return (
      <li className="flex items-start justify-between gap-3 rounded-2xl border-2 border-emerald-700 bg-emerald-50 p-4 text-emerald-950">
        <div className="min-w-0">
          <p className="text-xl font-bold leading-snug">{item.medication.drug_name}</p>
          <p className="mt-1 text-xl font-medium text-emerald-900">
            {item.taken_at_ist_label
              ? `Taken at ${item.taken_at_ist_label}`
              : "Already taken today"}
          </p>
        </div>
        <span className="inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-emerald-700 px-3 py-1.5 text-xl font-bold text-white">
          <CheckCircle2 className="h-6 w-6 shrink-0" aria-hidden="true" />
          <span>Taken</span>
        </span>
      </li>
    );
  }

  if (item.status === "due_now") {
    return (
      <li className="flex items-start justify-between gap-3 rounded-2xl border-2 border-amber-600 bg-amber-50 p-4 text-amber-950">
        <div className="min-w-0">
          <p className="text-xl font-bold leading-snug">{item.medication.drug_name}</p>
          <p className="mt-1 text-xl font-medium text-amber-950">
            {item.medication.dosage_text} • {item.medication.visual_description}
          </p>
        </div>
        <span className="inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-amber-600 px-3 py-1.5 text-xl font-bold text-slate-950">
          <Clock className="h-6 w-6 shrink-0" aria-hidden="true" />
          <span>Due</span>
        </span>
      </li>
    );
  }

  return (
    <li className="flex items-start justify-between gap-3 rounded-2xl border-2 border-slate-300 bg-slate-50 p-4 text-slate-950">
      <div className="min-w-0">
        <p className="text-xl font-bold leading-snug">{item.medication.drug_name}</p>
        <p className="mt-1 text-xl font-medium text-slate-800">
          {item.medication.dosage_text}
        </p>
      </div>
      <span className="inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-slate-800 px-3 py-1.5 text-xl font-semibold text-white">
        <Clock className="h-6 w-6 shrink-0" aria-hidden="true" />
        <span>Later</span>
      </span>
    </li>
  );
}

/**
 * Senior-accessible Patient View shell (minimum 20px body text, >=64px primary
 * buttons, zero text inputs or dropdowns).
 */
export function ParentVoicePlaceholder({
  dashboard,
  preferredLanguage,
  isLoading,
}: ParentVoicePlaceholderProps) {
  const [stageNotice, setStageNotice] = useState<string | null>(null);
  const currentSlot = dashboard?.current_ist_slot ?? "morning";
  const schedule = dashboard?.medication_schedule ?? [];

  return (
    <div
      data-testid="parent-voice-view"
      className="flex flex-col gap-5 bg-white p-4 text-slate-950 sm:p-5"
    >
      <div className="rounded-2xl border-2 border-emerald-700 bg-emerald-50 p-4">
        <div className="flex items-center gap-2 text-emerald-900">
          <ShieldCheck className="h-7 w-7 shrink-0" aria-hidden="true" />
          <span className="text-xl font-bold">
            {SLOT_LABELS[currentSlot]}
          </span>
        </div>
        <p className="mt-2 text-xl font-medium leading-relaxed text-slate-950">
          {GREETING_BY_LANGUAGE[preferredLanguage]}
        </p>
      </div>

      <div className="grid grid-cols-1 gap-3">
        <button
          type="button"
          onClick={() =>
            setStageNotice(
              "Live Voice Mic & Audio Recorder connects in Frontend Feature 2.",
            )
          }
          className="flex min-h-[72px] w-full items-center justify-center gap-3 rounded-2xl bg-emerald-700 px-5 py-4 text-2xl font-extrabold text-white shadow-md transition hover:bg-emerald-800"
        >
          <Mic className="h-8 w-8 shrink-0" aria-hidden="true" />
          <span>Hold &amp; Speak</span>
        </button>

        <button
          type="button"
          onClick={() =>
            setStageNotice(
              "Pill Strip & Device Camera Verification connects in Frontend Feature 4.",
            )
          }
          className="flex min-h-[64px] w-full items-center justify-center gap-3 rounded-2xl border-2 border-slate-900 bg-slate-100 px-5 py-3.5 text-xl font-bold text-slate-950 transition hover:bg-slate-200"
        >
          <Camera className="h-7 w-7 shrink-0" aria-hidden="true" />
          <span>Show Pill Strip</span>
        </button>
      </div>

      {stageNotice && (
        <div
          role="status"
          className="rounded-2xl border-2 border-amber-600 bg-amber-50 p-4 text-xl font-semibold text-amber-950"
        >
          {stageNotice}
        </div>
      )}

      <section aria-label="Today's Medicines">
        <h3 className="text-xl font-extrabold text-slate-950">
          Aaj Ki Dawaiyan ({schedule.length})
        </h3>
        {isLoading && schedule.length === 0 ? (
          <p className="mt-3 text-xl font-medium text-slate-800">
            Dawai list load ho rahi hai...
          </p>
        ) : schedule.length === 0 ? (
          <p className="mt-3 rounded-2xl border-2 border-slate-300 bg-slate-50 p-4 text-xl font-medium text-slate-900">
            Abhi koi dawai set nahi hai. Caregiver se Setup tab check karwayein.
          </p>
        ) : (
          <ul className="mt-3 flex flex-col gap-3">
            {schedule.slice(0, 4).map((item) => (
              <ScheduleStatusRow key={item.medication.id} item={item} />
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
