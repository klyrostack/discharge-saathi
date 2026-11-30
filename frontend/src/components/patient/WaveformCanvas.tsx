import { useEffect, useRef } from "react";

export interface WaveformCanvasProps {
  isRecording: boolean;
  isSpeaking: boolean;
  mediaStream: MediaStream | null;
  barCount?: number;
}

const DEFAULT_BAR_COUNT = 28;

function drawRoundedBar(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  width: number,
  height: number,
  fillStyle: string,
): void {
  const radius = Math.min(width / 2, height / 2);
  ctx.fillStyle = fillStyle;
  ctx.beginPath();
  if (typeof ctx.roundRect === "function") {
    ctx.roundRect(x, y, width, height, radius);
  } else {
    ctx.rect(x, y, width, height);
  }
  ctx.fill();
}

/**
 * 60fps AudioContext + AnalyserNode waveform visualizer for live microphone
 * amplitude and gentle speaking wave animation during TTS reply playback.
 */
export function WaveformCanvas({
  isRecording,
  isSpeaking,
  mediaStream,
  barCount = DEFAULT_BAR_COUNT,
}: WaveformCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const safeBarCount = Math.max(24, Math.min(32, barCount));

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) {
      return;
    }
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      return;
    }

    const width = canvas.width;
    const height = canvas.height;
    const gap = 4;
    const barWidth = Math.max(
      4,
      (width - gap * (safeBarCount - 1)) / safeBarCount,
    );

    const drawBaseline = () => {
      ctx.clearRect(0, 0, width, height);
      for (let i = 0; i < safeBarCount; i += 1) {
        const barHeight = 8;
        const x = i * (barWidth + gap);
        const y = (height - barHeight) / 2;
        drawRoundedBar(ctx, x, y, barWidth, barHeight, "#cbd5e1");
      }
    };

    if (!isRecording && !isSpeaking) {
      drawBaseline();
      return;
    }

    let rafId = 0;
    let audioCtx: AudioContext | null = null;
    let sourceNode: MediaStreamAudioSourceNode | null = null;
    let analyserNode: AnalyserNode | null = null;
    let freqData: Uint8Array<ArrayBuffer> | null = null;

    if (isRecording && mediaStream && typeof window !== "undefined") {
      const AudioCtxCtor =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext?: typeof AudioContext })
          .webkitAudioContext;
      if (AudioCtxCtor) {
        try {
          audioCtx = new AudioCtxCtor();
          analyserNode = audioCtx.createAnalyser();
          analyserNode.fftSize = 64;
          analyserNode.smoothingTimeConstant = 0.78;
          sourceNode = audioCtx.createMediaStreamSource(mediaStream);
          sourceNode.connect(analyserNode);
          freqData = new Uint8Array(
            new ArrayBuffer(analyserNode.frequencyBinCount),
          );
        } catch {
          // Gracefully degrade to simulated pulse bars if AudioContext is unavailable.
          audioCtx = null;
          analyserNode = null;
        }
      }
    }

    let phase = 0;
    const renderFrame = () => {
      phase += isRecording ? 0.16 : 0.09;
      ctx.clearRect(0, 0, width, height);

      if (analyserNode && freqData) {
        analyserNode.getByteFrequencyData(freqData);
      }

      for (let i = 0; i < safeBarCount; i += 1) {
        let ratio = 0.2;
        if (isRecording && analyserNode && freqData && freqData.length > 0) {
          const binIndex = Math.min(
            freqData.length - 1,
            Math.floor((i / safeBarCount) * freqData.length),
          );
          const amplitude = (freqData[binIndex] ?? 0) / 255;
          ratio = Math.max(0.14, amplitude);
        } else if (isRecording) {
          ratio = 0.25 + 0.55 * Math.abs(Math.sin(phase + i * 0.45));
        } else if (isSpeaking) {
          ratio = 0.2 + 0.42 * (0.5 + 0.5 * Math.sin(phase + i * 0.38));
        }

        const barHeight = Math.max(8, Math.round(ratio * (height - 8)));
        const x = i * (barWidth + gap);
        const y = (height - barHeight) / 2;
        const color = isRecording ? "#be123c" : "#047857";
        drawRoundedBar(ctx, x, y, barWidth, barHeight, color);
      }

      rafId = globalThis.requestAnimationFrame(renderFrame);
    };

    rafId = globalThis.requestAnimationFrame(renderFrame);

    return () => {
      globalThis.cancelAnimationFrame(rafId);
      try {
        sourceNode?.disconnect();
      } catch {
        // Ignore disconnect errors cleanly.
      }
      try {
        analyserNode?.disconnect();
      } catch {
        // Ignore disconnect errors cleanly.
      }
      if (audioCtx) {
        audioCtx.close().catch(() => {});
      }
    };
  }, [isRecording, isSpeaking, mediaStream, safeBarCount]);

  const ariaLabel = isRecording
    ? "Recording voice waveform"
    : isSpeaking
      ? "Speaking response waveform"
      : "Idle voice waveform";

  return (
    <div className="flex flex-col items-center gap-1 rounded-2xl border-2 border-slate-200 bg-slate-50 px-4 py-3">
      <canvas
        ref={canvasRef}
        width={320}
        height={56}
        role="img"
        aria-label={ariaLabel}
        data-testid="waveform-canvas"
        className="h-14 w-full max-w-[320px]"
      />
      <p className="text-xl font-bold text-slate-800">
        {isRecording
          ? "Awaaz sun raha hoon..."
          : isSpeaking
            ? "Jawab bol raha hoon..."
            : "Bolne ya sample clip par tap karein"}
      </p>
    </div>
  );
}
