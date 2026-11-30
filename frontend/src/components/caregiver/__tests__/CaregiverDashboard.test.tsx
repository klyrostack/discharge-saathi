import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { DashboardSnapshot, VoiceTurnResponse } from "../../../types/care";
import { CaregiverOverviewPanel } from "../CaregiverOverviewPanel";
import { buildSafeWhatsAppUrl } from "../WhatsAppShareCard";

const CAREGIVER_DASHBOARD: DashboardSnapshot = {
  patient: {
    id: "demo-ramesh-68",
    created_at: "2026-11-30T02:30:00Z",
    display_name: "Ramesh Sharma",
    age: 68,
    preferred_language: "hinglish",
    caregiver_name: "Ankit Sharma",
    caregiver_phone_masked: "+91-98XXXX4321",
    condition_summary: "Post-CABG Day 5, Hypertension & Diabetes",
  },
  active_care_plan: {
    id: "plan-1",
    created_at: "2026-11-30T02:30:00Z",
    patient_id: "demo-ramesh-68",
    discharge_date: "2026-11-25",
    hospital_note_summary: "Strict morning BP med schedule.",
    source_type: "seeded_demo",
    is_active: true,
    red_flag_symptoms: ["Chest pain", "SpO2 < 90%"],
  },
  current_ist_slot: "afternoon",
  medication_schedule: [
    {
      medication: {
        id: "med-telma",
        care_plan_id: "plan-1",
        drug_name: "Telma-H 40mg",
        generic_name: "Telmisartan + Hydrochlorothiazide",
        aliases: ["neeli goli"],
        visual_description: "Blue strip",
        dose_slots: ["morning"],
        food_instruction: "after_meal",
        min_interval_hours: 20,
        dosage_text: "1 tablet",
        purpose_simple: "BP Control",
      },
      status: "taken",
      taken_at_utc: "2026-11-30T02:40:00Z",
      taken_at_ist_label: "08:10 AM",
      blocked_attempt_count: 1,
      locked_until_utc: null,
    },
    {
      medication: {
        id: "med-ecosprin",
        care_plan_id: "plan-1",
        drug_name: "Ecosprin 75mg",
        generic_name: "Aspirin",
        aliases: ["khoon patla karne ki dawai"],
        visual_description: "White strip",
        dose_slots: ["afternoon"],
        food_instruction: "after_meal",
        min_interval_hours: 20,
        dosage_text: "1 tablet",
        purpose_simple: "Heart Protection",
      },
      status: "due_now",
      taken_at_utc: null,
      taken_at_ist_label: null,
      blocked_attempt_count: 0,
      locked_until_utc: null,
    },
  ],
  device_rules: [
    {
      id: "dev-o2",
      care_plan_id: "plan-1",
      device_name: "Pulse Oximeter & O2 Concentrator",
      aliases: ["oxygen meter"],
      normal_range_text: "SpO2 >= 94%",
      warning_threshold: { spo2_lt: 94 },
      critical_threshold: { spo2_lt: 92 },
      action_instruction_en: "Turn Oxygen Concentrator to 3 LPM immediately.",
      action_instruction_hinglish: "Oxygen 3 LPM chalayein.",
    },
  ],
  alerts: [
    {
      id: "alert-3",
      created_at: "2026-11-30T09:30:00Z",
      patient_id: "demo-ramesh-68",
      severity: "critical",
      alert_type: "vital_red_flag",
      summary_en: "RED FLAG: Parent reported breathlessness + SpO2 89%",
      patient_message: "SpO2 89% kam hai — Oxygen 3 LPM par lagayein.",
      whatsapp_dispatched: true,
    },
    {
      id: "alert-2",
      created_at: "2026-11-30T09:25:00Z",
      patient_id: "demo-ramesh-68",
      severity: "warning",
      alert_type: "double_dose_blocked",
      summary_en: "Double-dose prevented: Parent asked about Telma-H 40mg",
      patient_message: "Dobara mat lein!",
      whatsapp_dispatched: true,
    },
    {
      id: "alert-1",
      created_at: "2026-11-30T02:40:00Z",
      patient_id: "demo-ramesh-68",
      severity: "info",
      alert_type: "dose_taken",
      summary_en: "Telma-H 40mg taken (Morning dose logged)",
      patient_message: "Telma-H logged.",
      whatsapp_dispatched: false,
    },
  ],
  latest_voice_audit: null,
  whatsapp_summary: {
    patient_id: "demo-ramesh-68",
    patient_name: "Ramesh Sharma",
    summary_text: "URGENT: SpO2 89% reported! Telma-H double-dose blocked earlier.",
    wa_me_url:
      "https://wa.me/?text=URGENT%3A%20SpO2%2089%25%20reported!%20Telma-H%20double-dose%20blocked%20earlier.",
    has_critical_alerts: true,
    generated_at_ist: "3:00 PM IST",
  },
};

const RED_FLAG_TURN: VoiceTurnResponse = {
  transcript: "Saans phool rahi hai, oxygen 89 aa raha hai",
  detected_language: "hinglish",
  intent: {
    intent: "report_vital",
    medication_query: null,
    requested_slot: null,
    symptoms: ["breathlessness"],
    vitals: { spo2: 89, bp_sys: null, bp_dia: null, blood_sugar: null },
    device_query: "oxygen meter",
    language: "hinglish",
    raw_utterance: "Saans phool rahi hai, oxygen 89 aa raha hai",
    confidence: 0.96,
    user_self_corrected: false,
    extractor_provider: "deterministic",
    extractor_latency_ms: 3,
  },
  safety_decision: {
    verdict_code: "VITAL_CRITICAL_RED_FLAG",
    is_safe: false,
    should_log_dose: false,
    should_log_blocked_attempt: false,
    matched_med: null,
    blocked_reason_en: "SpO2 89% is below critical threshold (<92%)",
    last_taken_ist_str: null,
    device_instruction: "Start Home O2 Concentrator at 3 LPM",
    escalate_caregiver: true,
    call_108: true,
    facts_for_composer: { spo2: 89 },
  },
  patient_reply_text: "SpO2 89% kam hai — Oxygen 3 LPM par lagayein.",
  caregiver_summary_en: "RED FLAG: Patient reported SpO2 89% + breathlessness.",
  audio_base64: null,
  audio_mime_type: null,
  voice_trace: {
    stt_ms: 620,
    intent_ms: 3,
    safety_ms: 1,
    tts_ms: 480,
    total_ms: 1104,
    providers_used: { stt: "groq", tts: "sarvam" },
  },
  dashboard: CAREGIVER_DASHBOARD,
};

describe("Frontend Feature 6 — Live Caregiver Dashboard, Voice Trace & WhatsApp Escalation", () => {
  it("renders live VoiceEngineTrace, EmergencySOSBar, schedule, timeline filters, and encoded WhatsApp link", async () => {
    const user = userEvent.setup();

    render(
      <CaregiverOverviewPanel
        dashboard={CAREGIVER_DASHBOARD}
        latestVoiceTurn={RED_FLAG_TURN}
        isLoading={false}
        onRefresh={vi.fn()}
      />,
    );

    // 1. Caregiver Alert Dispatched banner + Emergency 108 link
    const sosBar = screen.getByTestId("caregiver-sos-bar");
    expect(sosBar).toHaveTextContent(/Caregiver Alert Dispatched to Ankit Sharma/i);
    expect(sosBar).toHaveTextContent(/\+91-98XXXX4321/);
    expect(screen.getByRole("link", { name: /emergency 108/i })).toHaveAttribute(
      "href",
      "tel:108",
    );

    // 2. Live 4-box Voice AI Safety Trace
    const trace = screen.getByTestId("voice-engine-trace");
    expect(trace).toHaveTextContent("Saans phool rahi hai, oxygen 89 aa raha hai");
    expect(trace).toHaveTextContent('"intent": "report_vital"');
    expect(trace).toHaveTextContent("VITAL_CRITICAL_RED_FLAG");
    expect(trace).toHaveTextContent(/STT: groq \(620ms\)/i);
    expect(trace).toHaveTextContent(/TTS: sarvam \(480ms\)/i);

    // 3. MedicationScheduleStatus
    const scheduleEl = screen.getByTestId("medication-schedule-status");
    expect(scheduleEl).toHaveTextContent("Telma-H 40mg");
    expect(scheduleEl).toHaveTextContent("1 Double-Dose Blocked");
    expect(scheduleEl).toHaveTextContent("Due Now");

    // 4. Timeline filter tabs: All (3) -> Alerts Only (2) -> Medicines (2)
    expect(screen.getAllByTestId("timeline-event-row")).toHaveLength(3);

    await user.click(screen.getByTestId("timeline-filter-alerts"));
    const alertRows = screen.getAllByTestId("timeline-event-row");
    expect(alertRows).toHaveLength(2);
    expect(alertRows[0]).toHaveTextContent(/RED FLAG/i);
    expect(alertRows[1]).toHaveTextContent(/Double-dose prevented/i);

    await user.click(screen.getByTestId("timeline-filter-medicines"));
    const medRows = screen.getAllByTestId("timeline-event-row");
    expect(medRows).toHaveLength(2);
    expect(medRows[0]).toHaveTextContent(/Double-dose prevented/i);
    expect(medRows[1]).toHaveTextContent(/Telma-H 40mg taken/i);

    // 5. Properly encoded wa.me link with noopener noreferrer
    const waLink = screen.getByTestId("whatsapp-share-link");
    expect(waLink).toHaveAttribute(
      "href",
      expect.stringContaining("https://wa.me/?text=URGENT"),
    );
    expect(waLink).toHaveAttribute("rel", "noopener noreferrer");
  });

  it("sanitizes unsafe WhatsApp URLs and encodes multiline alert briefs cleanly", () => {
    const encoded = buildSafeWhatsAppUrl("javascript:alert(1)", "Line 1\nLine 2 & SpO2 < 90%");
    expect(encoded).toBe(
      "https://wa.me/?text=Line%201%0ALine%202%20%26%20SpO2%20%3C%2090%25",
    );

    const evilHost = buildSafeWhatsAppUrl("https://evilwa.me/?text=phish", "Safe Brief");
    expect(evilHost).toBe("https://wa.me/?text=Safe%20Brief");
  });
});
