import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MAX_UPLOAD_BYTES } from "../../../api/client";
import { CareSessionProvider } from "../../../hooks/useCareSession";
import type { DashboardSnapshot, ParsedDischargePlan } from "../../../types/care";
import { DischargeSetupPanel } from "../DischargeSetupPanel";

const INITIAL_DASHBOARD: DashboardSnapshot = {
  patient: {
    id: "demo-ramesh-68",
    created_at: "2026-11-30T06:00:00Z",
    display_name: "Ramesh Sharma",
    age: 68,
    preferred_language: "hinglish",
    caregiver_name: "Ankit Sharma",
    caregiver_phone_masked: "+91-98XXXX4321",
    condition_summary: "Post-CABG Day 5",
  },
  active_care_plan: {
    id: "plan-1",
    created_at: "2026-11-30T06:00:00Z",
    patient_id: "demo-ramesh-68",
    discharge_date: "2026-11-25",
    hospital_note_summary: "Baseline seeded discharge plan",
    source_type: "seeded_demo",
    is_active: true,
    red_flag_symptoms: ["Chest pain"],
  },
  current_ist_slot: "morning",
  medication_schedule: [],
  device_rules: [],
  alerts: [],
  latest_voice_audit: null,
  whatsapp_summary: null,
};

const PARSED_PLAN_MOCK: ParsedDischargePlan = {
  patient_name: "Ramesh Sharma",
  condition_summary: "Post-CABG Cardiac Discharge Summary",
  medications: [
    {
      drug_name: "Telma-H 40mg",
      generic_name: "Telmisartan + Hydrochlorothiazide",
      aliases: ["neeli goli"],
      visual_description: "Blue blister strip",
      dose_slots: ["morning"],
      food_instruction: "after_meal",
      min_interval_hours: 20,
      dosage_text: "1 tablet",
      purpose_simple: "BP Control",
      source_quote: "Tab Telma-H 40mg 1-0-0 after breakfast",
      needs_verification: false,
    },
    {
      drug_name: "Dolo 650mg",
      generic_name: "Paracetamol",
      aliases: ["bukhar ki dawai"],
      visual_description: "White strip",
      dose_slots: ["sos"],
      food_instruction: "after_meal",
      min_interval_hours: 6,
      dosage_text: "1 tablet SOS",
      purpose_simple: "Fever / Pain",
      source_quote: "Tab Dolo 650mg SOS for fever",
      needs_verification: true,
    },
  ],
  device_rules: [
    {
      device_name: "Oxygen Concentrator",
      aliases: ["oxygen meter", "pulse oximeter"],
      normal_range_text: "SpO2 >= 94%",
      warning_threshold: { spo2_lt: 94 },
      critical_threshold: { spo2_lt: 92 },
      action_instruction_en: "Turn Oxygen Concentrator to 3 LPM if SpO2 < 92%",
      action_instruction_hinglish: "Oxygen 3 LPM par lagayein",
      source_quote: "Keep O2 at 3 LPM if SpO2 drops below 92%",
    },
  ],
  red_flag_symptoms: ["Chest pain", "SpO2 < 90%"],
  provider: "gemini_flash",
  latency_ms: 420,
  needs_verification: true,
};

const ACTIVATED_DASHBOARD: DashboardSnapshot = {
  ...INITIAL_DASHBOARD,
  active_care_plan: {
    id: "plan-uploaded-2",
    created_at: "2026-11-30T13:00:00Z",
    patient_id: "demo-ramesh-68",
    discharge_date: "2026-11-30",
    hospital_note_summary: "Post-CABG Cardiac Discharge Summary",
    source_type: "uploaded_discharge",
    is_active: true,
    red_flag_symptoms: ["Chest pain", "SpO2 < 90%"],
  },
  medication_schedule: [
    {
      medication: {
        id: "med-new-1",
        care_plan_id: "plan-uploaded-2",
        drug_name: "Telma-H 40mg",
        generic_name: "Telmisartan + Hydrochlorothiazide",
        aliases: ["neeli goli"],
        visual_description: "Blue blister strip",
        dose_slots: ["morning"],
        food_instruction: "after_meal",
        min_interval_hours: 20,
        dosage_text: "1 tablet",
        purpose_simple: "BP Control",
      },
      status: "due_now",
      taken_at_utc: null,
      taken_at_ist_label: null,
      blocked_attempt_count: 0,
      locked_until_utc: null,
    },
  ],
};

describe("Frontend Feature 5 — Discharge Setup, Demo Loader & Editable Preview", () => {
  beforeEach(() => {
    globalThis.localStorage?.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("supports 1-click demo load & dose reset, rejects invalid/oversized files, and saves edited care plan", async () => {
    const user = userEvent.setup();
    let capturedSavePayload: string | null = null;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/health")) {
        return new Response(
          JSON.stringify({ status: "ok", database: "ok", providers: {} }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/dashboard") || url.endsWith("/api/demo/reset")) {
        return new Response(JSON.stringify(INITIAL_DASHBOARD), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.endsWith("/api/parse-discharge")) {
        return new Response(JSON.stringify(PARSED_PLAN_MOCK), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.endsWith("/care-plan")) {
        capturedSavePayload = typeof init?.body === "string" ? init.body : null;
        return new Response(JSON.stringify(ACTIVATED_DASHBOARD), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify({ error: "Not found", code: "NOT_FOUND" }), {
        status: 404,
        headers: { "Content-Type": "application/json" },
      });
    });

    render(
      <CareSessionProvider>
        <DischargeSetupPanel />
      </CareSessionProvider>,
    );

    // 1. 1-Click Demo Load & Reset Today's Doses
    await user.click(screen.getByTestId("load-demo-patient-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("demo-loader-status")).toHaveTextContent(
        /Loaded sample patient: Ramesh Sharma/i,
      );
    });

    await user.click(screen.getByTestId("reset-demo-doses-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("demo-loader-status")).toHaveTextContent(
        /08:10 AM Telma-H taken baseline restored/i,
      );
    });

    // 2. Reject invalid .exe & oversized files client-side via drag-and-drop without touching fileInput.files
    const dropzone = screen.getByTestId("discharge-dropzone");
    const fileInput = screen.getByTestId("discharge-file-input") as HTMLInputElement;
    const exeFile = new File(["MZ"], "trojan.exe", {
      type: "application/x-msdownload",
    });
    fireEvent.drop(dropzone, { dataTransfer: { files: [exeFile] } });
    await waitFor(() => {
      expect(screen.getByTestId("discharge-upload-error")).toHaveTextContent(
        /Unsupported file format/i,
      );
    });

    const hugePdf = new File([new Uint8Array(MAX_UPLOAD_BYTES + 1)], "huge.pdf", {
      type: "application/pdf",
    });
    fireEvent.drop(dropzone, { dataTransfer: { files: [hugePdf] } });
    await waitFor(() => {
      expect(screen.getByTestId("discharge-upload-error")).toHaveTextContent(/10 MB/i);
    });

    // 3. Upload valid discharge PDF -> render editable preview -> remove 2nd row -> save
    const validPdf = new File(["%PDF-1.4 discharge note"], "discharge.pdf", {
      type: "application/pdf",
    });
    await user.upload(fileInput, validPdf);

    await waitFor(() => {
      expect(screen.getByTestId("care-plan-preview")).toBeInTheDocument();
    });

    expect(screen.getByText(/Always verify extracted discharge rules/i)).toBeInTheDocument();
    expect(screen.getByText(/Tab Telma-H 40mg 1-0-0 after breakfast/i)).toBeInTheDocument();
    expect(screen.getByText(/Oxygen Concentrator — SpO2 >= 94%/i)).toBeInTheDocument();

    // Remove the second medication (Dolo 650mg) before activating
    await user.click(screen.getByTestId("remove-med-row-1"));
    expect(screen.queryByTestId("preview-med-row-1")).not.toBeInTheDocument();

    await user.click(screen.getByTestId("activate-care-plan-btn"));

    await waitFor(() => {
      expect(screen.getByTestId("care-plan-activated-banner")).toHaveTextContent(
        /Care Plan activated with 1 medication/i,
      );
    });

    expect(capturedSavePayload).not.toBeNull();
    const parsedSaved = JSON.parse(capturedSavePayload!) as {
      medications: Array<{ drug_name: string }>;
      source_type: string;
    };
    expect(parsedSaved.source_type).toBe("uploaded_discharge");
    expect(parsedSaved.medications).toHaveLength(1);
    expect(parsedSaved.medications[0].drug_name).toBe("Telma-H 40mg");
  });
});
