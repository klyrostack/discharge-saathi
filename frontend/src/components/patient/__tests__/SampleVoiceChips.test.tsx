import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SampleVoiceChips } from "../SampleVoiceChips";

describe("SampleVoiceChips Component", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders all 4 multilingual sample clips and highlights cleanly when requested", () => {
    render(
      <SampleVoiceChips
        highlighted={true}
        onAudioCaptured={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    const container = screen.getByTestId("sample-voice-chips");
    expect(container).toHaveClass("border-amber-700");
    expect(screen.getByTestId("sample-clip-hinglish-double-dose")).toBeInTheDocument();
    expect(screen.getByTestId("sample-clip-urdu-sugar-symptom")).toBeInTheDocument();
    expect(screen.getByTestId("sample-clip-hindi-spo2-red-flag")).toBeInTheDocument();
    expect(screen.getByTestId("sample-clip-english-lunch-med")).toBeInTheDocument();
  });

  it("fetches real audio clip from /samples/ and routes Blob through onAudioCaptured", async () => {
    const user = userEvent.setup();
    const onAudioCaptured = vi.fn().mockResolvedValue(undefined);
    const sampleBytes = new Uint8Array([0x49, 0x44, 0x33, 0x04]);

    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(sampleBytes, {
        status: 200,
        headers: { "Content-Type": "audio/mpeg" },
      }),
    );

    render(<SampleVoiceChips onAudioCaptured={onAudioCaptured} />);

    await user.click(screen.getByTestId("sample-clip-hinglish-double-dose"));

    expect(fetchSpy).toHaveBeenCalledWith(
      "/samples/hinglish_double_dose.mp3",
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
    expect(onAudioCaptured).toHaveBeenCalledTimes(1);
    const [capturedBlob, durationMs, signal] = onAudioCaptured.mock.calls[0];
    expect(capturedBlob.size).toBe(4);
    expect(capturedBlob.type).toBe("audio/mpeg");
    expect(typeof capturedBlob.arrayBuffer).toBe("function");
    expect(durationMs).toBe(2500);
    expect(signal).toBeInstanceOf(AbortSignal);
  });

  it("reports fetch failures gracefully via onError without throwing", async () => {
    const user = userEvent.setup();
    const onAudioCaptured = vi.fn();
    const onError = vi.fn();

    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response("Missing", { status: 404 }),
    );

    render(
      <SampleVoiceChips onAudioCaptured={onAudioCaptured} onError={onError} />,
    );

    await user.click(screen.getByTestId("sample-clip-hindi-spo2-red-flag"));

    expect(onAudioCaptured).not.toHaveBeenCalled();
    expect(onError).toHaveBeenCalledWith(
      expect.stringContaining("failed to load (404)"),
    );
  });
});
