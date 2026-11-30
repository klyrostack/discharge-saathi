import { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  OctagonAlert,
  PhoneCall,
  ShieldCheck,
  Siren,
} from "lucide-react";
import type {
  DashboardSnapshot,
  DoseSlot,
  LanguageMode,
  MedicationScheduleItem,
  SafetyDecision,
  VoiceTurnResponse,
} from "../../types/care";

export interface VerdictBannerProps {
  voiceTurn: VoiceTurnResponse | null;
  dashboard: DashboardSnapshot | null;
  preferredLanguage: LanguageMode;
  isLoadingSchedule?: boolean;
  onCallFamily?: () => void;
}

type VerdictVariant = "safe" | "blocked" | "emergency" | "caution";

interface VerdictPresentation {
  variant: VerdictVariant;
  badgeText: string;
  helperText: string | null;
}

const VERDICT_PRESENTATION_MAP: Record<SafetyDecision["verdict_code"], VerdictPresentation> = {
  ALLOW_AND_LOG_DOSE: {
    variant: "safe",
    badgeText: "✅ ALLOWED / LOGGED",
    helperText: null,
  },
  DOSE_INFO_ALREADY_TAKEN: {
    variant: "safe",
    badgeText: "✅ ALREADY LOGGED TODAY",
    helperText: null,
  },
  VITAL_NORMAL: {
    variant: "safe",
    badgeText: "✅ VITALS SAFE",
    helperText: null,
  },
  GENERAL_SCHEDULE_SUMMARY: {
    variant: "safe",
    badgeText: "✅ TODAY SCHEDULE",
    helperText: null,
  },
  BLOCK_DOUBLE_DOSE: {
    variant: "blocked",
    badgeText: "⛔ BLOCKED DOUBLE-DOSE",
    helperText: "Dubara mat lein — aaj ki yeh dose pehle hi register ho chuki hai.",
  },
  VITAL_CRITICAL_RED_FLAG: {
    variant: "emergency",
    badgeText: "🚨 RED FLAG / EMERGENCY",
    helperText: "Turant doctor ya 108 emergency se sampark karein. Family ko alert bhej diya gaya hai.",
  },
  UNKNOWN_MEDICATION_REFUSE: {
    variant: "caution",
    badgeText: "⚠️ UNCERTAIN / CONFIRM",
    helperText: "Yeh dawai aapke discharge card mein nahi mili — bina family ya doctor se pooche na lein.",
  },
  WARN_WRONG_TIME_SLOT: {
    variant: "caution",
    badgeText: "⚠️ WRONG TIME / CHECK",
    helperText: "Abhi is dawai ka sahi waqt nahi hai — slot aur khane ke baad/pehle check karein.",
  },
  VITAL_WARNING_DEVICE_GUIDE: {
    variant: "caution",
    badgeText: "⚠️ CAUTION / CHECK VITALS",
    helperText: "Reading dubara check karein aur family ko batayein.",
  },
  NEED_CLARIFICATION: {
    variant: "caution",
    badgeText: "⚠️ CONFIRM MEDICINE",
    helperText: "Awaaz ya dawai ka naam clear nahi hua — strip dikhayein ya family se confirm karein.",
  },
};

function classifyVerdict(decision: SafetyDecision): VerdictPresentation {
  if (decision.call_108 || decision.verdict_code === "VITAL_CRITICAL_RED_FLAG") {
    return VERDICT_PRESENTATION_MAP.VITAL_CRITICAL_RED_FLAG;
  }
  return VERDICT_PRESENTATION_MAP[decision.verdict_code];
}

const GREETING_BY_LANGUAGE: Record<LanguageMode, string> = {
  auto: "Namaste! Dawai ya BP/Oxygen check ke liye mic dabayein.",
  hinglish: "Namaste! Dawai ya BP/Oxygen check ke liye mic dabayein.",
  urdu: "السلام علیکم! دوا یا بی پی/آکسیجن چیک کرنے کے لیے مائیک دبائیں۔",
  hindi: "नमस्ते! दवाई या बीपी/ऑक्सीजन जांच के लिए माइक दबाएँ।",
  english: "Hello! Tap the microphone button above to ask about any medicine or vital.",
};

interface DailySlotPillSpec {
  slot: DoseSlot;
  title: string;
}

const DAILY_SLOT_PILLS: readonly DailySlotPillSpec[] = [
  { slot: "morning", title: "Morning" },
  { slot: "afternoon", title: "Lunch" },
  { slot: "night", title: "Night" },
];

function summarizeSlotStatus(
  slot: DoseSlot,
  schedule: MedicationScheduleItem[],
): { iconLabel: string; styleClass: string } {
  const itemsInSlot = schedule.filter((item) => item.medication.dose_slots.includes(slot));
  if (itemsInSlot.length === 0) {
    return {
      iconLabel: "⏳ None",
      styleClass: "border-slate-300 bg-slate-100 text-slate-900",
    };
  }
  if (itemsInSlot.every((item) => item.status === "taken")) {
    return {
      iconLabel: "✅ Taken",
      styleClass: "border-emerald-700 bg-emerald-50 text-emerald-950",
    };
  }
  if (itemsInSlot.some((item) => item.status === "due_now")) {
    return {
      iconLabel: "⏳ Due",
      styleClass: "border-amber-600 bg-amber-50 text-amber-950",
    };
  }
  return {
    iconLabel: "⏳",
    styleClass: "border-slate-300 bg-slate-100 text-slate-900",
  };
}

function getVariantClasses(variant: VerdictVariant): string {
  switch (variant) {
    case "safe":
      return "border-emerald-700 bg-emerald-50 text-emerald-950";
    case "blocked":
      return "border-rose-700 bg-rose-50 text-rose-950";
    case "emergency":
      return "border-rose-800 bg-rose-100 text-rose-950 ring-4 ring-rose-500/40";
    case "caution":
      return "border-amber-600 bg-amber-50 text-amber-950";
  }
}

function VerdictIcon({ variant }: { variant: VerdictVariant }) {
  switch (variant) {
    case "safe":
      return <CheckCircle2 className="h-8 w-8 shrink-0 text-emerald-700" aria-hidden="true" />;
    case "blocked":
      return <OctagonAlert className="h-8 w-8 shrink-0 text-rose-700" aria-hidden="true" />;
    case "emergency":
      return <Siren className="h-8 w-8 shrink-0 animate-pulse text-rose-800" aria-hidden="true" />;
    case "caution":
      return <AlertTriangle className="h-8 w-8 shrink-0 text-amber-700" aria-hidden="true" />;
  }
}

/**
 * High-contrast senior Verdict Card paired with read-only Today Pill Strip badges.
 */
export function VerdictBanner({
  voiceTurn,
  dashboard,
  preferredLanguage,
  isLoadingSchedule = false,
  onCallFamily,
}: VerdictBannerProps) {
  const [familyNotified, setFamilyNotified] = useState<boolean>(false);
  const schedule = dashboard?.medication_schedule ?? [];
  const presentation = voiceTurn ? classifyVerdict(voiceTurn.safety_decision) : null;

  const handleFamilyClick = () => {
    setFamilyNotified(true);
    onCallFamily?.();
  };

  return (
    <div className="flex flex-col gap-5">
      <div aria-live="polite" data-testid="verdict-banner-region">
        {voiceTurn && presentation ? (
          <section
            data-testid={`verdict-card-${presentation.variant}`}
            className={`rounded-2xl border-2 p-5 shadow-sm ${getVariantClasses(presentation.variant)}`}
          >
            <div className="flex items-start gap-3">
              <VerdictIcon variant={presentation.variant} />
              <div className="min-w-0 flex-1">
                <p
                  data-testid="verdict-badge"
                  className={`inline-block rounded-xl px-3 py-1 text-xl font-extrabold ${
                    presentation.variant === "emergency"
                      ? "animate-pulse bg-rose-800 text-white"
                      : presentation.variant === "blocked"
                        ? "bg-rose-700 text-white"
                        : presentation.variant === "caution"
                          ? "bg-amber-600 text-slate-950"
                          : "bg-emerald-700 text-white"
                  }`}
                >
                  {presentation.badgeText}
                </p>

                {voiceTurn.transcript && (
                  <p className="mt-3 text-xl font-semibold text-slate-800">
                    &ldquo;{voiceTurn.transcript}&rdquo;
                  </p>
                )}

                <p
                  data-testid="verdict-reply-text"
                  className="mt-2 text-2xl font-extrabold leading-snug"
                >
                  {voiceTurn.patient_reply_text}
                </p>

                {voiceTurn.safety_decision.last_taken_ist_str && (
                  <p className="mt-2 text-xl font-bold">
                    Last logged: {voiceTurn.safety_decision.last_taken_ist_str}
                  </p>
                )}

                {voiceTurn.safety_decision.device_instruction && (
                  <p className="mt-2 text-xl font-semibold">
                    {voiceTurn.safety_decision.device_instruction}
                  </p>
                )}

                {presentation.helperText && (
                  <p className="mt-2 text-xl font-medium">{presentation.helperText}</p>
                )}
              </div>
            </div>

            {presentation.variant === "emergency" && (
              <div className="mt-4 grid grid-cols-1 gap-3">
                <a
                  href="tel:108"
                  className="flex min-h-[64px] w-full items-center justify-center gap-3 rounded-2xl bg-rose-700 px-5 py-4 text-2xl font-extrabold text-white shadow-md transition hover:bg-rose-800"
                >
                  <PhoneCall className="h-7 w-7 shrink-0" aria-hidden="true" />
                  <span>Call 108</span>
                </a>
                <button
                  type="button"
                  onClick={handleFamilyClick}
                  className="flex min-h-[64px] w-full items-center justify-center gap-3 rounded-2xl border-2 border-rose-800 bg-white px-5 py-4 text-xl font-extrabold text-rose-950 transition hover:bg-rose-50"
                >
                  <PhoneCall className="h-7 w-7 shrink-0 text-rose-700" aria-hidden="true" />
                  <span>
                    Call Family ({dashboard?.patient.caregiver_name ?? "Caregiver"})
                  </span>
                </button>
                {familyNotified && (
                  <p
                    role="status"
                    className="rounded-xl border border-rose-700 bg-white px-4 py-3 text-xl font-bold text-rose-950"
                  >
                    Alert sent to {dashboard?.patient.caregiver_name ?? "Family"} (
                    {dashboard?.patient.caregiver_phone_masked ?? "Registered number"})
                  </p>
                )}
              </div>
            )}
          </section>
        ) : (
          <section
            data-testid="verdict-card-idle"
            className="rounded-2xl border-2 border-emerald-700 bg-emerald-50 p-4 text-emerald-950"
          >
            <div className="flex items-center gap-2 text-emerald-900">
              <ShieldCheck className="h-7 w-7 shrink-0" aria-hidden="true" />
              <span className="text-xl font-bold">DischargeSaathi Ready</span>
            </div>
            <p className="mt-2 text-xl font-medium leading-relaxed text-slate-950">
              {GREETING_BY_LANGUAGE[preferredLanguage]}
            </p>
          </section>
        )}
      </div>

      {/* Quick Today Pill Strip Status Pills (Read-Only Senior Visual Badges) */}
      <section aria-label="Quick Today Pill Strip Status">
        <h3 className="text-xl font-extrabold text-slate-950">
          Today Pill Strip Status
        </h3>
        <div
          role="list"
          data-testid="today-slot-pills"
          className="mt-3 grid grid-cols-3 gap-2"
        >
          {DAILY_SLOT_PILLS.map((slotSpec) => {
            const summary = summarizeSlotStatus(slotSpec.slot, schedule);
            return (
              <div
                key={slotSpec.slot}
                role="listitem"
                className={`flex flex-col items-center justify-center rounded-2xl border-2 px-2 py-3 text-center ${summary.styleClass}`}
              >
                <span className="text-xl font-extrabold">{slotSpec.title}</span>
                <span className="mt-1 text-xl font-bold">{summary.iconLabel}</span>
              </div>
            );
          })}
        </div>

        {isLoadingSchedule && schedule.length === 0 ? (
          <p className="mt-3 text-xl font-medium text-slate-800">
            Dawai list load ho rahi hai...
          </p>
        ) : schedule.length > 0 ? (
          <ul className="mt-3 flex flex-col gap-2.5" aria-label="Today Medications List">
            {schedule.slice(0, 4).map((item) => (
              <li
                key={item.medication.id}
                className={`flex items-center justify-between gap-3 rounded-2xl border-2 p-3.5 ${
                  item.status === "taken"
                    ? "border-emerald-700 bg-emerald-50 text-emerald-950"
                    : item.status === "due_now"
                      ? "border-amber-600 bg-amber-50 text-amber-950"
                      : "border-slate-300 bg-slate-50 text-slate-950"
                }`}
              >
                <div className="min-w-0">
                  <p className="text-xl font-bold leading-snug">
                    {item.medication.drug_name}
                  </p>
                  <p className="text-xl font-medium">
                    {item.taken_at_ist_label
                      ? `Taken at ${item.taken_at_ist_label}`
                      : item.medication.dosage_text}
                  </p>
                </div>
                <span className="inline-flex shrink-0 items-center gap-1 text-xl font-extrabold">
                  {item.status === "taken" ? (
                    <>
                      <CheckCircle2 className="h-6 w-6 text-emerald-700" aria-hidden="true" />
                      <span>✅</span>
                    </>
                  ) : (
                    <>
                      <Clock className="h-6 w-6 text-amber-700" aria-hidden="true" />
                      <span>⏳</span>
                    </>
                  )}
                </span>
              </li>
            ))}
          </ul>
        ) : null}
      </section>
    </div>
  );
}
