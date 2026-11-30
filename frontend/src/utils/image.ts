import { ApiError, MAX_UPLOAD_BYTES } from "../api/client";

export const MAX_IMAGE_WIDTH_PX = 1280;
export const DEFAULT_JPEG_QUALITY = 0.82;

export const ALLOWED_IMAGE_MIME_TYPES: ReadonlySet<string> = new Set([
  "image/jpeg",
  "image/png",
  "image/webp",
]);

export interface ImagePrepareOptions {
  maxWidth?: number;
  quality?: number;
}

export function computeTargetDimensions(
  sourceWidth: number,
  sourceHeight: number,
  maxWidth: number = MAX_IMAGE_WIDTH_PX,
): { width: number; height: number } {
  const safeW = Math.max(1, Math.round(sourceWidth));
  const safeH = Math.max(1, Math.round(sourceHeight));
  if (safeW <= maxWidth) {
    return { width: safeW, height: safeH };
  }
  const scale = maxWidth / safeW;
  return {
    width: maxWidth,
    height: Math.max(1, Math.round(safeH * scale)),
  };
}

/** Validates image MIME type and size <= 10 MB before any decoding/upload. */
export function validateImageFile(file: File): string {
  const normalizedMime = file.type.split(";")[0]?.trim().toLowerCase() ?? "";
  if (!ALLOWED_IMAGE_MIME_TYPES.has(normalizedMime)) {
    throw new ApiError(
      "Sirf JPEG, PNG ya WEBP photo select karein.",
      { code: "UNSUPPORTED_IMAGE_TYPE" },
    );
  }
  if (file.size <= 0) {
    throw new ApiError("Selected photo file is empty.", {
      code: "EMPTY_FILE",
    });
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    throw new ApiError(
      `Photo size ${(MAX_UPLOAD_BYTES / (1024 * 1024)).toFixed(0)} MB limit se zyada hai.`,
      { code: "FILE_TOO_LARGE" },
    );
  }
  return normalizedMime;
}

async function decodeImageDimensionsAndDraw(
  file: File,
  maxWidth: number,
  quality: number,
): Promise<File | null> {
  if (typeof document === "undefined") {
    return null;
  }

  // Probe canvas 2D support before allocating/decoding an offscreen image.
  const probeCanvas = document.createElement("canvas");
  if (!probeCanvas.getContext("2d")) {
    return null;
  }

  let bitmap: ImageBitmap | null = null;
  let objectUrl: string | null = null;

  try {
    let sourceWidth = 0;
    let sourceHeight = 0;
    let drawSource: CanvasImageSource | null = null;

    if (typeof createImageBitmap === "function") {
      bitmap = await createImageBitmap(file);
      sourceWidth = bitmap.width;
      sourceHeight = bitmap.height;
      drawSource = bitmap;
    } else if (typeof Image !== "undefined" && typeof URL.createObjectURL === "function") {
      objectUrl = URL.createObjectURL(file);
      const loadedImg = await new Promise<HTMLImageElement>((resolve, reject) => {
        const img = new Image();
        const timerId = globalThis.setTimeout(() => {
          reject(new Error("Image decode timed out"));
        }, 2000);
        img.onload = () => {
          globalThis.clearTimeout(timerId);
          resolve(img);
        };
        img.onerror = () => {
          globalThis.clearTimeout(timerId);
          reject(new Error("Image decode failed"));
        };
        img.src = objectUrl as string;
      });
      sourceWidth = loadedImg.naturalWidth || loadedImg.width;
      sourceHeight = loadedImg.naturalHeight || loadedImg.height;
      drawSource = loadedImg;
    }

    if (!drawSource || sourceWidth <= 0 || sourceHeight <= 0) {
      return null;
    }

    const target = computeTargetDimensions(sourceWidth, sourceHeight, maxWidth);
    const canvas = document.createElement("canvas");
    canvas.width = target.width;
    canvas.height = target.height;

    const ctx = canvas.getContext("2d");
    if (!ctx) {
      return null;
    }

    ctx.drawImage(drawSource, 0, 0, target.width, target.height);

    const compressedBlob = await new Promise<Blob | null>((resolve) => {
      if (typeof canvas.toBlob !== "function") {
        resolve(null);
        return;
      }
      canvas.toBlob((blob) => resolve(blob), "image/jpeg", quality);
    });

    if (!compressedBlob || compressedBlob.size <= 0) {
      return null;
    }

    const baseName = file.name.replace(/\.[^.]+$/, "") || "pill-photo";
    return new File([compressedBlob], `${baseName}.jpg`, {
      type: "image/jpeg",
    });
  } catch {
    return null;
  } finally {
    if (bitmap && typeof bitmap.close === "function") {
      bitmap.close();
    }
    if (objectUrl && typeof URL.revokeObjectURL === "function") {
      URL.revokeObjectURL(objectUrl);
    }
  }
}

/**
 * Validates image MIME/size and resizes down to maxWidth (1280px) JPEG cleanly.
 * Gracefully preserves already-validated original File if offscreen canvas is unavailable.
 */
export async function validateAndPrepareImage(
  file: File,
  options: ImagePrepareOptions = {},
): Promise<File> {
  validateImageFile(file);
  const { maxWidth = MAX_IMAGE_WIDTH_PX, quality = DEFAULT_JPEG_QUALITY } = options;

  const compressed = await decodeImageDimensionsAndDraw(file, maxWidth, quality);
  return compressed ?? file;
}
