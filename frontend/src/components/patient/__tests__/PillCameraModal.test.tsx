import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { PillCheckResponse } from "../../../types/care";
import { PillCameraModal } from "../PillCameraModal";

const MOCK_BLOCKED_RESPONSE: PillCheckResponse = {
  identification: {
    item_type: "medication_strip",
    detected_name: "Telma-H 40mg",
    detected_reading: { spo2: null, bp_sys: null, bp_dia: null, blood_sugar: null },
    confidence: 0.94,
    visual_cues: "Blue strip labelled TELMA-H 40mg",
  },
  verdict_code: "BLOCK_DOUBLE_DOSE",
  safety_decision: {
    verdict_code: "BLOCK_DOUBLE_DOSE",
    is_safe: false,
    should_log_dose: false,
    should_log_blocked_attempt: true,
    matched_med: null,
    blocked_reason_en: "Already taken this morning at 8:15 AM IST",
    last_taken_ist_str: "8:15 AM IST",
    device_instruction: null,
    escalate_caregiver: false,
    call_108: false,
    facts_for_composer: {},
  },
  patient_message_hinglish: "Rukiye! Aap Telma-H 40mg subah le chuke hain. Dobara mat lein!",
  patient_message_en: "Hold on! You already took Telma-H 40mg this morning. Do not double dose.",
  caregiver_alert_logged: true,
  provider: "gemini_flash",
  latency_ms: 410,
};

const MOCK_LOW_CONFIDENCE_RESPONSE: PillCheckResponse = {
  identification: {
    item_type: "medication_strip",
    detected_name: "Unclear Strip",
    detected_reading: { spo2: null, bp_sys: null, bp_dia: null, blood_sugar: null },
    confidence: 0.42,
    visual_cues: "Blurry lighting",
  },
  verdict_code: "ALLOW_AND_LOG_DOSE",
  safety_decision: null,
  patient_message_hinglish: "Photo thodi dhundhli hai.",
  patient_message_en: "Photo is blurry.",
  caregiver_alert_logged: false,
  provider: "gemini_flash",
  latency_ms: 350,
};

describe("PillCameraModal Component", () => {
  const originalCreateObjectUrl = Object.getOwnPropertyDescriptor(
    URL,
    "createObjectURL",
  );
  const originalRevokeObjectUrl = Object.getOwnPropertyDescriptor(
    URL,
    "revokeObjectURL",
  );

  afterEach(() => {
    if (originalCreateObjectUrl) {
      Object.defineProperty(URL, "createObjectURL", originalCreateObjectUrl);
    } else {
      Reflect.deleteProperty(URL, "createObjectURL");
    }
    if (originalRevokeObjectUrl) {
      Object.defineProperty(URL, "revokeObjectURL", originalRevokeObjectUrl);
    } else {
      Reflect.deleteProperty(URL, "revokeObjectURL");
    }
    vi.restoreAllMocks();
  });

  it("uploads a pill photo to POST /api/check-pill, handles BLOCK_DOUBLE_DOSE, and revokes preview URLs on close", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    const onSpeakReply = vi.fn().mockResolvedValue(undefined);
    const onRefreshDashboard = vi.fn().mockResolvedValue(undefined);
    const revokeSpy = vi.fn();
    Object.defineProperty(URL, "revokeObjectURL", {
      configurable: true,
      writable: true,
      value: revokeSpy,
    });
    Object.defineProperty(URL, "createObjectURL", {
      configurable: true,
      writable: true,
      value: vi.fn(() => "blob:mock-preview-1"),
    });

    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(MOCK_BLOCKED_RESPONSE), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    render(
      <PillCameraModal
        isOpen={true}
        patientId="demo-ramesh-68"
        preferredLanguage="hinglish"
        onClose={onClose}
        onSpeakReply={onSpeakReply}
        onRefreshDashboard={onRefreshDashboard}
      />,
    );

    const fileInput = screen.getByTestId("pill-file-input") as HTMLInputElement;
    const validFile = new File([new Uint8Array([0xff, 0xd8, 0xff, 0xe0])], "strip.jpg", {
      type: "image/jpeg",
    });
    await user.upload(fileInput, validFile);

    await waitFor(() => {
      expect(screen.getByTestId("pill-verdict-blocked")).toBeInTheDocument();
    });

    expect(fetchSpy).toHaveBeenCalledWith(
      "http://localhost:8000/api/check-pill",
      expect.objectContaining({ method: "POST", body: expect.any(FormData) }),
    );
    expect(screen.getByTestId("pill-verdict-message")).toHaveTextContent(
      /Telma-H 40mg subah le chuke hain/i,
    );
    expect(onSpeakReply).toHaveBeenCalledWith(
      expect.objectContaining({
        text: expect.stringContaining("Dobara mat lein"),
      }),
    );
    expect(onRefreshDashboard).toHaveBeenCalledTimes(1);

    await user.click(screen.getByTestId("close-pill-modal"));
    expect(revokeSpy).toHaveBeenCalledWith("blob:mock-preview-1");
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("forces AMBER uncertain warning when Vision confidence < 0.65 and supports 1-click Demo Pill Photo thumbnails", async () => {
    const user = userEvent.setup();
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/samples/telma_h_strip.jpg")) {
        return new Response(new Uint8Array([0xff, 0xd8, 0xff, 0xe0]), {
          status: 200,
          headers: { "Content-Type": "image/jpeg" },
        });
      }
      return new Response(JSON.stringify(MOCK_LOW_CONFIDENCE_RESPONSE), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    render(
      <PillCameraModal
        isOpen={true}
        patientId="demo-ramesh-68"
        preferredLanguage="hinglish"
        onClose={vi.fn()}
        onSpeakReply={vi.fn().mockResolvedValue(undefined)}
        onRefreshDashboard={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    await user.click(screen.getByTestId("demo-pill-telma-h"));

    await waitFor(() => {
      expect(screen.getByTestId("pill-verdict-uncertain")).toBeInTheDocument();
    });

    expect(fetchSpy).toHaveBeenCalledWith("/samples/telma_h_strip.jpg");
    expect(fetchSpy).toHaveBeenCalledWith(
      "http://localhost:8000/api/check-pill",
      expect.objectContaining({ method: "POST" }),
    );
    expect(screen.getByTestId("pill-verdict-uncertain")).toHaveTextContent(
      /NOT CONFIRMED — DO NOT GUESS/i,
    );
    expect(screen.getByTestId("pill-verdict-message")).toHaveTextContent(
      /confirm kiye bina dawai na lein/i,
    );
  });
});
