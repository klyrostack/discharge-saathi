import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  MAX_RECORDING_DURATION_MS,
  selectSupportedAudioMimeType,
  useAudioRecorder,
} from "../useAudioRecorder";

interface MockTrack {
  stop: ReturnType<typeof vi.fn>;
}

class MockMediaRecorder {
  static isTypeSupported = vi.fn(
    (mime: string): boolean =>
      mime === "audio/webm;codecs=opus" || mime === "audio/webm",
  );
  static instances: MockMediaRecorder[] = [];

  state: RecordingState = "inactive";
  mimeType: string;
  ondataavailable: ((event: BlobEvent) => void) | null = null;
  onstop: (() => void) | null = null;
  onerror: ((event: Event) => void) | null = null;

  constructor(_stream: MediaStream, options?: MediaRecorderOptions) {
    this.mimeType = options?.mimeType || "audio/webm";
    MockMediaRecorder.instances.push(this);
  }

  start(): void {
    this.state = "recording";
  }

  stop(): void {
    if (this.state === "inactive") {
      return;
    }
    this.state = "inactive";
    const chunk = new Blob(["mock-audio-data"], { type: this.mimeType });
    this.ondataavailable?.({ data: chunk } as unknown as BlobEvent);
    this.onstop?.();
  }
}

describe("useAudioRecorder Hook", () => {
  let trackMock: MockTrack;
  let streamMock: MediaStream;
  let getUserMediaMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    vi.useFakeTimers();
    MockMediaRecorder.instances = [];
    MockMediaRecorder.isTypeSupported = vi.fn(
      (mime: string): boolean =>
        mime === "audio/webm;codecs=opus" || mime === "audio/webm",
    );

    trackMock = { stop: vi.fn() };
    streamMock = {
      getTracks: () => [trackMock as unknown as MediaStreamTrack],
    } as unknown as MediaStream;

    getUserMediaMock = vi.fn().mockResolvedValue(streamMock);

    vi.stubGlobal("MediaRecorder", MockMediaRecorder);
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia: getUserMediaMock },
    });
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("selects Safari/iOS mp4 fallback MIME when webm is unsupported", () => {
    MockMediaRecorder.isTypeSupported = vi.fn(
      (mime: string): boolean => mime === "audio/mp4",
    );
    expect(selectSupportedAudioMimeType()).toBe("audio/mp4");
  });

  it("captures audio on valid stop (>= 400ms), submits, and releases MediaStream tracks", async () => {
    const onAudioCaptured = vi.fn().mockResolvedValue(undefined);
    const { result } = renderHook(() => useAudioRecorder({ onAudioCaptured }));

    expect(result.current.status).toBe("idle");

    await act(async () => {
      await result.current.startRecording();
    });

    expect(result.current.status).toBe("recording");
    expect(result.current.mimeType).toBe("audio/webm;codecs=opus");
    expect(getUserMediaMock).toHaveBeenCalledWith({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    });

    await act(async () => {
      vi.advanceTimersByTime(650);
    });
    expect(result.current.durationMs).toBeGreaterThanOrEqual(600);

    await act(async () => {
      result.current.stopRecording();
      await Promise.resolve();
    });

    expect(onAudioCaptured).toHaveBeenCalledTimes(1);
    const [capturedBlob, capturedDuration] = onAudioCaptured.mock.calls[0];
    expect(capturedBlob).toBeInstanceOf(Blob);
    expect(capturedDuration).toBeGreaterThanOrEqual(600);
    expect(trackMock.stop).toHaveBeenCalledTimes(1);
    expect(result.current.status).toBe("idle");
  });

  it("rejects micro-taps under 400ms without submitting and stops tracks", async () => {
    const onAudioCaptured = vi.fn().mockResolvedValue(undefined);
    const { result } = renderHook(() => useAudioRecorder({ onAudioCaptured }));

    await act(async () => {
      await result.current.startRecording();
    });

    await act(async () => {
      vi.advanceTimersByTime(200);
      result.current.stopRecording();
      await Promise.resolve();
    });

    expect(onAudioCaptured).not.toHaveBeenCalled();
    expect(result.current.status).toBe("error");
    expect(result.current.error?.code).toBe("TOO_SHORT");
    expect(trackMock.stop).toHaveBeenCalledTimes(1);
  });

  it("auto-stops recording at 30 seconds max duration", async () => {
    const onAudioCaptured = vi.fn().mockResolvedValue(undefined);
    const { result } = renderHook(() => useAudioRecorder({ onAudioCaptured }));

    await act(async () => {
      await result.current.startRecording();
    });

    await act(async () => {
      vi.advanceTimersByTime(MAX_RECORDING_DURATION_MS + 50);
      await Promise.resolve();
    });

    expect(onAudioCaptured).toHaveBeenCalledTimes(1);
    expect(trackMock.stop).toHaveBeenCalledTimes(1);
    expect(result.current.status).toBe("idle");
  });

  it("handles permission denied and missing microphone gracefully", async () => {
    const deniedErr = new DOMException("Permission denied", "NotAllowedError");
    getUserMediaMock.mockRejectedValueOnce(deniedErr);

    const { result } = renderHook(() => useAudioRecorder());

    await act(async () => {
      await result.current.startRecording();
    });

    expect(result.current.status).toBe("error");
    expect(result.current.error?.code).toBe("PERMISSION_DENIED");
    expect(result.current.error?.isPermissionBlocked).toBe(true);

    const notFoundErr = new DOMException("No mic", "NotFoundError");
    getUserMediaMock.mockRejectedValueOnce(notFoundErr);

    await act(async () => {
      await result.current.startRecording();
    });

    expect(result.current.status).toBe("error");
    expect(result.current.error?.code).toBe("NO_MICROPHONE");
    expect(result.current.error?.isHardwareMissing).toBe(true);
  });

  it("stops recorder and releases mic tracks cleanly on unmount", async () => {
    const { result, unmount } = renderHook(() => useAudioRecorder());

    await act(async () => {
      await result.current.startRecording();
    });

    unmount();

    expect(trackMock.stop).toHaveBeenCalled();
    expect(MockMediaRecorder.instances[0].state).toBe("inactive");
  });
});
