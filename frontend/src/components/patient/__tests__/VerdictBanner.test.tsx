import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { DashboardSnapshot, SafetyDecision, VoiceTurnResponse } from "../../../types/care";
import { BigMicButton } from "../BigMicButton";
import { VerdictBanner } from "../VerdictBanner";

const BASE_DASHBOARD: DashboardSnapshot = {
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
  active_care_plan: null,
  current_ist_slot: "morning",
  medication_schedule: [
    {
      medication: {
        id: "med-telma",
        care_plan_id: "plan-1",
        drug_name: "Telma-H 40mg",
        generic_name: "Telmisartan",
        aliases: ["neeli goli"],
        visual_description: "Blue strip",
        dose_slots: ["morning"],
        food_instruction: "after_meal",
        min_interval_hours: 20,
        dosage_text: "1 tablet",
        purpose_simple: "BP control",
      },
      status: "taken",
      taken_at_utc: "2026-11-30T02:40:00Z",
      taken_at_ist_label: "8:10 AM IST",
      blocked_attempt_count: 0,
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
        purpose_simple: "Heart protection",
      },
      status: "due_now",
      taken_at_utc: null,
      taken_at_ist_label: null,
      blocked_attempt_count: 0,
      locked_until_utc: null,
    },
    {
      medication: {
        id: "med-glycomet",
        care_plan_id: "plan-1",
        drug_name: "Glycomet-GP 1",
        generic_name: "Metformin + Glimepiride",
        aliases: ["sugar wali"],
        visual_description: "Yellow strip",
        dose_slots: ["night"],
        food_instruction: "after_meal",
        min_interval_hours: 10,
        dosage_text: "1 tablet",
        purpose_simple: "Diabetes control",
      },
      status: "upcoming",
      taken_at_utc: null,
      taken_at_ist_label: null,
      blocked_attempt_count: 0,
      locked_until_utc: null,
    },
  ],
  device_rules: [],
  alerts: [],
  latest_voice_audit: null,
  whatsapp_summary: null,
};

function makeTurn(
  decision: Partial<SafetyDecision>,
  replyText: string,
  transcript = "Neeli goli kha lu?",
): VoiceTurnResponse {
  return {
    transcript,
    detected_language: "hinglish",
    intent: {
      intent: "check_dose",
      medication_query: "neeli goli",
      requested_slot: "morning",
      symptoms: [],
      vitals: { spo2: null, bp_sys: null, bp_dia: null, blood_sugar: null },
      device_query: null,
      language: "hinglish",
      raw_utterance: transcript,
      confidence: 0.95,
      user_self_corrected: false,
      extractor_provider: "deterministic",
      extractor_latency_ms: 4,
    },
    safety_decision: {
      verdict_code: "ALLOW_AND_LOG_DOSE",
      is_safe: true,
      should_log_dose: true,
      should_log_blocked_attempt: false,
      matched_med: null,
      blocked_reason_en: null,
      last_taken_ist_str: null,
      device_instruction: null,
      escalate_caregiver: false,
      call_108: false,
      facts_for_composer: {},
      ...decision,
    },
    patient_reply_text: replyText,
    caregiver_summary_en: "Evaluated safely.",
    audio_base64: null,
    audio_mime_type: null,
    voice_trace: {
      stt_ms: 120,
      intent_ms: 5,
      safety_ms: 2,
      tts_ms: 0,
      total_ms: 127,
      providers_used: { stt: "groq", safety: "deterministic" },
    },
    dashboard: BASE_DASHBOARD,
  };
}

describe("Frontend Feature 2 — VerdictBanner & BigMicButton", () => {
  it("renders ALLOWED / LOGGED verdict and read-only Today Pill Strip pills", () => {
    const turn = makeTurn(
      { verdict_code: "ALLOW_AND_LOG_DOSE", is_safe: true },
      "Haan Baba, subah ki Telma-H abhi le sakte hain (Logged ✅)",
    );

    const { container } = render(
      <VerdictBanner
        voiceTurn={turn}
        dashboard={BASE_DASHBOARD}
        preferredLanguage="hinglish"
      />,
    );

    expect(screen.getByTestId("verdict-banner-region")).toHaveAttribute(
      "aria-live",
      "polite",
    );
    expect(screen.getByTestId("verdict-card-safe")).toBeInTheDocument();
    expect(screen.getByTestId("verdict-badge")).toHaveTextContent(/ALLOWED \/ LOGGED/i);
    expect(screen.getByTestId("verdict-reply-text")).toHaveTextContent(
      "Telma-H abhi le sakte hain",
    );

    const pills = screen.getByTestId("today-slot-pills");
    expect(pills).toHaveTextContent("Morning");
    expect(pills).toHaveTextContent("✅ Taken");
    expect(pills).toHaveTextContent("Lunch");
    expect(pills).toHaveTextContent("⏳ Due");
    expect(pills).toHaveTextContent("Night");

    // Verify strict zero-input senior rule inside VerdictBanner
    expect(container.querySelectorAll("input, textarea, select")).toHaveLength(0);
  });

  it("renders BLOCKED DOUBLE-DOSE red warning with last taken timestamp", () => {
    const turn = makeTurn(
      {
        verdict_code: "BLOCK_DOUBLE_DOSE",
        is_safe: false,
        last_taken_ist_str: "8:10 AM IST",
      },
      "Rukiye! Telma-H aaj subah 8:10 AM par le chuke hain. Dobara mat lein!",
    );

    render(
      <VerdictBanner
        voiceTurn={turn}
        dashboard={BASE_DASHBOARD}
        preferredLanguage="hinglish"
      />,
    );

    expect(screen.getByTestId("verdict-card-blocked")).toBeInTheDocument();
    expect(screen.getByTestId("verdict-badge")).toHaveTextContent(
      /BLOCKED DOUBLE-DOSE/i,
    );
    expect(screen.getByText(/Last logged: 8:10 AM IST/i)).toBeInTheDocument();
  });

  it("renders RED FLAG emergency card with 1-tap Call 108 and Call Family actions", async () => {
    const user = userEvent.setup();
    const onCallFamily = vi.fn();
    const turn = makeTurn(
      {
        verdict_code: "VITAL_CRITICAL_RED_FLAG",
        is_safe: false,
        escalate_caregiver: true,
        call_108: true,
      },
      "SpO2 89% kam hai — Oxygen 3 LPM par lagayein, family ko alert bhej diya hai",
      "Mera oxygen 89 aa raha hai",
    );

    render(
      <VerdictBanner
        voiceTurn={turn}
        dashboard={BASE_DASHBOARD}
        preferredLanguage="hinglish"
        onCallFamily={onCallFamily}
      />,
    );

    expect(screen.getByTestId("verdict-card-emergency")).toBeInTheDocument();
    expect(screen.getByTestId("verdict-badge")).toHaveTextContent(
      /RED FLAG \/ EMERGENCY/i,
    );
    expect(screen.getByRole("link", { name: /call 108/i })).toHaveAttribute(
      "href",
      "tel:108",
    );

    await user.click(screen.getByRole("button", { name: /call family/i }));
    expect(onCallFamily).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("status")).toHaveTextContent(/Ankit Sharma/i);
  });

  it("renders UNCERTAIN / CONFIRM amber card when medication is unknown", () => {
    const turn = makeTurn(
      { verdict_code: "UNKNOWN_MEDICATION_REFUSE", is_safe: false },
      "Yeh dawai aapke card mein nahi hai. Family se pooche bina mat lein.",
      "Kya main Brufen kha lu?",
    );

    render(
      <VerdictBanner
        voiceTurn={turn}
        dashboard={BASE_DASHBOARD}
        preferredLanguage="english"
      />,
    );

    expect(screen.getByTestId("verdict-card-caution")).toBeInTheDocument();
    expect(screen.getByTestId("verdict-badge")).toHaveTextContent(
      /UNCERTAIN \/ CONFIRM/i,
    );
    expect(
      screen.getByText(/discharge card mein nahi mili/i),
    ).toBeInTheDocument();
  });

  it("supports BigMicButton tap labels, Spacebar trigger, and Cancel action", async () => {
    const user = userEvent.setup();
    const onStart = vi.fn();
    const onStop = vi.fn();
    const onCancel = vi.fn();

    const { rerender } = render(
      <BigMicButton
        status="idle"
        durationMs={0}
        onStart={onStart}
        onStop={onStop}
        onCancel={onCancel}
      />,
    );

    expect(screen.getByTestId("mic-status-label")).toHaveTextContent(
      "Bolo / بولیں / Speak",
    );

    await user.keyboard(" ");
    expect(onStart).toHaveBeenCalledTimes(1);

    rerender(
      <BigMicButton
        status="recording"
        durationMs={4200}
        onStart={onStart}
        onStop={onStop}
        onCancel={onCancel}
      />,
    );

    expect(screen.getByTestId("mic-status-label")).toHaveTextContent(
      "Sun raha hoon... Tap to Stop",
    );
    expect(screen.getByTestId("mic-duration-badge")).toHaveTextContent("0:04 / 0:30");

    await user.click(screen.getByTestId("mic-cancel-button"));
    expect(onCancel).toHaveBeenCalledTimes(1);
  });
});
