import { useState } from "react";
import { CheckCircle2 } from "lucide-react";
import { DEFAULT_PATIENT_ID, useCareSession } from "../../hooks/useCareSession";
import type {
  DashboardSnapshot,
  LanguageMode,
  ParsedDischargePlan,
} from "../../types/care";
import { CarePlanPreview } from "./CarePlanPreview";
import { DemoPatientLoader } from "./DemoPatientLoader";
import { DischargeUploadCard } from "./DischargeUploadCard";

export interface DischargeSetupPanelProps {
  preferredLanguage?: LanguageMode;
  onChangeLanguage?: (language: LanguageMode) => void;
  dashboard?: DashboardSnapshot | null;
  isResetting?: boolean;
  onResetDemo?: () => void;
}

export function DischargeSetupPanel(props: DischargeSetupPanelProps = {}) {
  const session = useCareSession();
  const [parsedPlan, setParsedPlan] = useState<ParsedDischargePlan | null>(null);
  const [activationMessage, setActivationMessage] = useState<string | null>(null);

  const preferredLanguage = props.preferredLanguage ?? session.preferredLanguage;
  const onChangeLanguage = props.onChangeLanguage ?? session.setPreferredLanguage;
  const dashboard = props.dashboard ?? session.dashboard;
  const isResetting = props.isResetting ?? session.isResetting;

  const handleLoadDemoPatient = async (): Promise<boolean> => {
    setParsedPlan(null);
    setActivationMessage(null);
    session.setPatientId(DEFAULT_PATIENT_ID);
    const snapshot = await session.refreshDashboard(DEFAULT_PATIENT_ID);
    return snapshot !== null;
  };

  const handleResetDemoDoses = async (): Promise<boolean> => {
    setParsedPlan(null);
    setActivationMessage(null);
    if (props.onResetDemo) {
      props.onResetDemo();
      return true;
    }
    return session.resetDemoAndSync();
  };

  const handlePlanSaved = (snapshot: DashboardSnapshot) => {
    session.setDashboardSnapshot(snapshot);
    session.setLatestVoiceTurn(null);
    setParsedPlan(null);
    setActivationMessage(
      `Care Plan activated with ${snapshot.medication_schedule.length} medication(s). Parent Voice View is now live.`,
    );
  };

  return (
    <div className="flex flex-col gap-5" data-testid="discharge-setup-panel">
      <DemoPatientLoader
        preferredLanguage={preferredLanguage}
        onChangeLanguage={onChangeLanguage}
        isLoading={session.isLoadingDashboard}
        isResetting={isResetting}
        activePatientName={dashboard?.patient.display_name}
        onLoadDemoPatient={handleLoadDemoPatient}
        onResetDemoDoses={handleResetDemoDoses}
      />

      <DischargeUploadCard
        onPlanParsed={(plan) => {
          setActivationMessage(null);
          setParsedPlan(plan);
        }}
      />

      {activationMessage && (
        <div
          role="status"
          data-testid="care-plan-activated-banner"
          className="flex items-center gap-2 rounded-xl border border-emerald-300 bg-emerald-50 p-3.5 text-sm font-bold text-emerald-950"
        >
          <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-700" aria-hidden="true" />
          <span>{activationMessage}</span>
        </div>
      )}

      {parsedPlan && (
        <CarePlanPreview
          parsedPlan={parsedPlan}
          patientId={session.patientId}
          onSaved={handlePlanSaved}
          onDiscard={() => setParsedPlan(null)}
        />
      )}

      {dashboard?.active_care_plan && (
        <section
          aria-label="Current Active Discharge Summary"
          className="rounded-xl border border-slate-200 bg-slate-50 p-4"
        >
          <h3 className="text-sm font-bold uppercase tracking-wide text-slate-700">
            Active Hospital Discharge Summary
          </h3>
          <p className="mt-1 text-sm text-slate-900">
            {dashboard.active_care_plan.hospital_note_summary}
          </p>
          {dashboard.active_care_plan.red_flag_symptoms.length > 0 && (
            <div className="mt-2.5 flex flex-wrap gap-1.5">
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
      )}
    </div>
  );
}
