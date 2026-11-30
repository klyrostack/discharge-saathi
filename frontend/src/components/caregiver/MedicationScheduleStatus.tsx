import { CheckCircle2, Clock, OctagonAlert, Stethoscope } from "lucide-react";
import type {
  DeviceRuleRead,
  DoseSlot,
  MedicationScheduleItem,
} from "../../types/care";

export interface MedicationScheduleStatusProps {
  schedule: MedicationScheduleItem[];
  deviceRules: DeviceRuleRead[];
  currentIstSlot: DoseSlot;
}

const SLOT_TITLES: Record<DoseSlot, string> = {
  morning: "Morning (06:00–11:00 IST)",
  afternoon: "Afternoon (12:00–16:00 IST)",
  night: "Night (19:00–23:00 IST)",
  sos: "SOS / As Needed",
};

function StatusChip({ item }: { item: MedicationScheduleItem }) {
  if (item.status === "taken") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-1 text-xs font-bold text-emerald-950">
        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
        <span>
          Taken {item.taken_at_ist_label ? `at ${item.taken_at_ist_label}` : ""}
        </span>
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

/**
 * Caregiver dose schedule matrix grouped cleanly across Morning/Afternoon/Night
 * alongside active home-device monitoring thresholds.
 */
export function MedicationScheduleStatus({
  schedule,
  deviceRules,
  currentIstSlot,
}: MedicationScheduleStatusProps) {
  const slotsOrder: DoseSlot[] = ["morning", "afternoon", "night", "sos"];

  return (
    <section
      aria-label="Medication Schedule Status"
      data-testid="medication-schedule-status"
      className="flex flex-col gap-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-sm font-bold uppercase tracking-wide text-slate-700">
          Today&apos;s Prescribed Doses ({schedule.length})
        </h4>
        <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-bold text-slate-800">
          Current IST Window: {currentIstSlot.toUpperCase()}
        </span>
      </div>

      {schedule.length === 0 ? (
        <p className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-sm text-slate-700">
          No medications scheduled yet. Load Demo Patient or upload a discharge summary.
        </p>
      ) : (
        <div className="grid grid-cols-1 gap-2.5">
          {slotsOrder.map((slot) => {
            const slotItems = schedule.filter((item) =>
              item.medication.dose_slots.includes(slot),
            );
            if (slotItems.length === 0) {
              return null;
            }
            return (
              <div
                key={slot}
                className="rounded-xl border border-slate-200 bg-white p-3"
              >
                <p className="text-xs font-extrabold uppercase tracking-wide text-slate-600">
                  {SLOT_TITLES[slot]}
                </p>
                <div className="mt-2 flex flex-col gap-2">
                  {slotItems.map((item) => (
                    <div
                      key={`${slot}-${item.medication.id}`}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-slate-50 px-3 py-2"
                    >
                      <div>
                        <span className="font-bold text-slate-950">
                          {item.medication.drug_name}
                        </span>
                        <span className="ml-2 text-xs text-slate-600">
                          {item.medication.dosage_text} •{" "}
                          {item.medication.food_instruction.replaceAll("_", " ")} •{" "}
                          Min {item.medication.min_interval_hours}h gap
                        </span>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        {item.blocked_attempt_count > 0 && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2.5 py-1 text-xs font-bold text-rose-900">
                            <OctagonAlert className="h-3.5 w-3.5" aria-hidden="true" />
                            <span>{item.blocked_attempt_count} Double-Dose Blocked</span>
                          </span>
                        )}
                        <StatusChip item={item} />
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {deviceRules.length > 0 && (
        <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
          <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-slate-700">
            <Stethoscope className="h-4 w-4 text-emerald-700" aria-hidden="true" />
            <span>Home Device Monitoring Rules ({deviceRules.length})</span>
          </div>
          <ul className="mt-2 flex flex-col gap-1.5">
            {deviceRules.map((rule) => (
              <li key={rule.id} className="text-xs text-slate-800">
                <strong>{rule.device_name}:</strong> {rule.normal_range_text} —{" "}
                {rule.action_instruction_en}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
