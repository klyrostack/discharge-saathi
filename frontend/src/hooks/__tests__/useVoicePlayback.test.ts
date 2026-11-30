import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { buildValidatedAudioDataUri, useVoicePlayback } from "../useVoicePlayback";

interface MockAudioInstance {
  src: string;
  currentTime: number;
  play: ReturnType<typeof vi.fn>;
  pause: ReturnType<typeof vi.fn>;
  onended: (() => void) | null;
  onerror: (() => void) | null;
}

describe("useVoicePlayback Hook", () => {
  let audioInstances: MockAudioInstance[];
  let nextPlayImpl: (() => Promise<void>) | null;
  let speakMock: ReturnType<typeof vi.fn>;
  let cancelMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    audioInstances = [];
    nextPlayImpl = null;
    speakMock = vi.fn();
    cancelMock = vi.fn();

    class MockAudio {
      src: string;
      currentTime = 0;
      onended: (() => void) | null = null;
      onerror: (() => void) | null = null;
      pause = vi.fn();
      play = vi.fn(() => {
        if (nextPlayImpl) {
          return nextPlayImpl();
        }
        return Promise.resolve();
      });

      constructor(src: string) {
        this.src = src;
        audioInstances.push(this);
      }
    }

    class MockUtterance {
      text: string;
      lang = "";
      rate = 1;
      voice: SpeechSynthesisVoice | null = null;
      onend: (() => void) | null = null;
      onerror: (() => void) | null = null;

      constructor(text: string) {
        this.text = text;
      }
    }

    vi.stubGlobal("Audio", MockAudio);
    vi.stubGlobal("SpeechSynthesisUtterance", MockUtterance);
    Object.defineProperty(window, "speechSynthesis", {
      configurable: true,
      value: {
        speak: speakMock,
        cancel: cancelMock,
        getVoices: () => [
          { lang: "hi-IN", name: "Hindi" } as SpeechSynthesisVoice,
          { lang: "ur-PK", name: "Urdu" } as SpeechSynthesisVoice,
        ],
      },
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("validates only audio/mp3 or audio/wav base64 URIs", () => {
    expect(buildValidatedAudioDataUri("SGVsbG8=", "audio/mpeg")).toBe(
      "data:audio/mp3;base64,SGVsbG8=",
    );
    expect(buildValidatedAudioDataUri("UklGRg==", "audio/wav")).toBe(
      "data:audio/wav;base64,UklGRg==",
    );
    expect(buildValidatedAudioDataUri("<script>", "audio/mp3")).toBeNull();
    expect(buildValidatedAudioDataUri("SGVsbG8=", "text/html")).toBeNull();
  });

  it("plays backend MP3 audio and stops overlapping audio before starting new reply", async () => {
    const { result } = renderHook(() => useVoicePlayback());

    await act(async () => {
      await result.current.playReply({
        text: "Haan Baba, Telma-H le sakte hain.",
        language: "hinglish",
        audioBase64: "SUQzBAAAAA==",
        audioMimeType: "audio/mpeg",
      });
    });

    expect(audioInstances).toHaveLength(1);
    expect(audioInstances[0].src).toBe("data:audio/mp3;base64,SUQzBAAAAA==");
    expect(result.current.isPlaying).toBe(true);
    expect(result.current.playbackSource).toBe("backend_audio");

    await act(async () => {
      await result.current.playReply({
        text: "Rukiye! Dobara mat lein.",
        language: "hinglish",
        audioBase64: "UklGRg==",
        audioMimeType: "audio/wav",
      });
    });

    expect(audioInstances[0].pause).toHaveBeenCalledTimes(1);
    expect(audioInstances).toHaveLength(2);
    expect(audioInstances[1].src).toBe("data:audio/wav;base64,UklGRg==");

    act(() => {
      audioInstances[1].onended?.();
    });
    expect(result.current.isPlaying).toBe(false);
  });

  it("falls back to browser speechSynthesis when backend audio is null", async () => {
    const { result } = renderHook(() => useVoicePlayback());

    await act(async () => {
      await result.current.playReply({
        text: "آپ کی دوا صبح ہو چکی ہے",
        language: "urdu",
        audioBase64: null,
        audioMimeType: null,
      });
    });

    expect(audioInstances).toHaveLength(0);
    expect(speakMock).toHaveBeenCalledTimes(1);
    const spokenUtterance = speakMock.mock.calls[0][0] as { lang: string };
    expect(spokenUtterance.lang).toBe("ur-PK");
    expect(result.current.playbackSource).toBe("speech_synthesis");
    expect(result.current.isPlaying).toBe(true);
  });

  it("surfaces autoplayBlocked cleanly without throwing when browser blocks autoplay", async () => {
    nextPlayImpl = () =>
      Promise.reject(new DOMException("Autoplay blocked", "NotAllowedError"));

    const { result } = renderHook(() => useVoicePlayback());

    await act(async () => {
      await result.current.playReply({
        text: "Test message",
        language: "english",
        audioBase64: "SUQzBAAAAA==",
        audioMimeType: "audio/mp3",
      });
    });

    expect(result.current.autoplayBlocked).toBe(true);
    expect(result.current.isPlaying).toBe(false);
    expect(speakMock).not.toHaveBeenCalled();
  });
});
