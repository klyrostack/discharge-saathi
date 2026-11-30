import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../../../App";
import type { DashboardSnapshot, HealthResponse } from "../../../types/care";
import { ErrorBoundary } from "../ErrorBoundary";

const MOCK_DASHBOARD: DashboardSnapshot = {
  patient: {
    id: "demo-ramesh-68",
    created_at: "2026-11-30T06:00:00Z",
    display_name: "Ramesh Sharma",
    age: 68,
    preferred_language: "hinglish",
    caregiver_name: "Ankit Sharma",
    caregiver_phone_masked: "+91-98XXXX4321",
    condition_summary: "Post-CABG Day 5, Hypertension & Type-2 Diabetes",
  },
  active_care_plan: {
    id: "plan-demo-1",
    created_at: "2026-11-30T06:00:00Z",
    patient_id: "demo-ramesh-68",
    discharge_date: "2026-11-25",
    hospital_note_summary: "Strict morning BP medication schedule; avoid double dosing.",
    source_type: "seeded_demo",
    is_active: true,
    red_flag_symptoms: ["Chest pain", "SpO2 below 92%"],
  },
  current_ist_slot: "morning",
  medication_schedule: [
    {
      medication: {
        id: "med-telma",
        care_plan_id: "plan-demo-1",
        drug_name: "Telma-H 40mg",
        generic_name: "Telmisartan + Hydrochlorothiazide",
        aliases: ["neeli goli", "bp ki dawai"],
        visual_description: "Blue strip tablet",
        dose_slots: ["morning"],
        food_instruction: "after_meal",
        min_interval_hours: 20,
        dosage_text: "1 tablet",
        purpose_simple: "Blood Pressure control",
      },
      status: "taken",
      taken_at_utc: "2026-11-30T02:45:00Z",
      taken_at_ist_label: "8:15 AM IST",
      blocked_attempt_count: 1,
      locked_until_utc: null,
    },
    {
      medication: {
        id: "med-ecosprin",
        care_plan_id: "plan-demo-1",
        drug_name: "Ecosprin 75mg",
        generic_name: "Aspirin",
        aliases: ["khoon patla karne ki dawai"],
        visual_description: "Small white tablet",
        dose_slots: ["afternoon"],
        food_instruction: "after_meal",
        min_interval_hours: 20,
        dosage_text: "1 tablet",
        purpose_simple: "Heart clot protection",
      },
      status: "due_now",
      taken_at_utc: null,
      taken_at_ist_label: null,
      blocked_attempt_count: 0,
      locked_until_utc: null,
    },
  ],
  device_rules: [],
  alerts: [
    {
      id: "alert-1",
      created_at: "2026-11-30T03:00:00Z",
      patient_id: "demo-ramesh-68",
      severity: "warning",
      alert_type: "double_dose_blocked",
      summary_en: "Blocked repeat Telma-H 40mg morning attempt.",
      patient_message: "Aapne subah wali BP ki goli pehle hi le li hai.",
      whatsapp_dispatched: true,
    },
  ],
  latest_voice_audit: null,
  whatsapp_summary: {
    patient_id: "demo-ramesh-68",
    patient_name: "Ramesh Sharma",
    summary_text: "Morning Telma-H taken at 8:15 AM IST; 1 double-dose attempt safely blocked.",
    wa_me_url: "https://wa.me/?text=DischargeSaathi",
    has_critical_alerts: false,
    generated_at_ist: "12:00 PM IST",
  },
};

function mockApiSuccess(): void {
  const healthPayload: HealthResponse = {
    status: "ok",
    database: "ok",
    providers: { groq: true, gemini: true, sarvam: false, openrouter: true },
  };

  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = typeof input === "string" ? input : input.toString();
    if (url.endsWith("/api/health")) {
      return new Response(JSON.stringify(healthPayload), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (url.includes("/dashboard")) {
      return new Response(JSON.stringify(MOCK_DASHBOARD), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    return new Response(JSON.stringify({ error: "Not found", code: "NOT_FOUND" }), {
      status: 404,
      headers: { "Content-Type": "application/json" },
    });
  });
}

describe("Frontend Feature 1 — App Shell, Split-Screen Judge View & ErrorBoundary", () => {
  beforeEach(() => {
    globalThis.localStorage?.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders Parent Voice view, Caregiver tab, and Setup tab cleanly and switches tabs", async () => {
    mockApiSuccess();
    const user = userEvent.setup();

    render(<App />);

    await waitFor(() => {
      expect(screen.getByTestId("health-status-pill")).toHaveTextContent(
        "API Connected",
      );
    });

    expect(screen.getByTestId("active-patient-badge")).toHaveTextContent(
      "Ramesh Sharma, 68",
    );
    expect(screen.getByRole("link", { name: /108 emergency sos/i })).toHaveAttribute(
      "href",
      "tel:108",
    );

    const parentView = screen.getByTestId("parent-voice-view");
    expect(parentView.querySelectorAll("input, textarea, select")).toHaveLength(0);
    expect(parentView).toHaveTextContent("Telma-H 40mg");

    // Caregiver tab is active initially
    expect(screen.getByTestId("caregiver-dashboard-panel")).toBeInTheDocument();
    expect(screen.getByText(/1 Double-Dose Blocked/i)).toBeInTheDocument();

    // Switch to Setup tab via Desktop inspector tab
    await user.click(screen.getByRole("tab", { name: /discharge plan setup/i }));
    expect(screen.getByTestId("discharge-setup-panel")).toBeInTheDocument();

    // Change spoken language to Urdu and confirm top badge updates
    await user.click(screen.getByRole("radio", { name: /^urdu\b/i }));
    expect(screen.getByTestId("language-status-badge")).toHaveTextContent("Urdu");

    // Switch back via mobile Family tab
    await user.click(screen.getByRole("tab", { name: /family/i }));
    expect(screen.getByTestId("caregiver-dashboard-panel")).toBeInTheDocument();
  });

  it("displays an amber offline banner gracefully if /api/health fails", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Connection refused"));

    render(<App />);

    await waitFor(() => {
      expect(screen.getByTestId("health-status-pill")).toHaveTextContent("Offline");
    });

    expect(screen.getByTestId("offline-banner")).toHaveTextContent(
      /backend offline/i,
    );
    expect(screen.getByTestId("parent-voice-view")).toBeInTheDocument();
  });

  it("catches render errors inside ErrorBoundary and recovers on Reset Session", async () => {
    const user = userEvent.setup();
    const consoleErrorSpy = vi
      .spyOn(console, "error")
      .mockImplementation(() => {});

    let shouldThrow = true;
    function UnstableChild() {
      if (shouldThrow) {
        throw new Error("Simulated UI failure");
      }
      return <div data-testid="recovered-content">Session Healthy</div>;
    }

    render(
      <ErrorBoundary>
        <UnstableChild />
      </ErrorBoundary>,
    );

    expect(screen.getByRole("alert")).toHaveTextContent("Session Needs a Quick Reset");
    expect(screen.getByText("Simulated UI failure")).toBeInTheDocument();

    shouldThrow = false;
    await user.click(screen.getByRole("button", { name: /reset session/i }));

    expect(screen.getByTestId("recovered-content")).toHaveTextContent("Session Healthy");
    expect(consoleErrorSpy).toHaveBeenCalled();
  });
});
