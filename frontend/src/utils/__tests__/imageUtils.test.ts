import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, MAX_UPLOAD_BYTES } from "../../api/client";
import {
  computeTargetDimensions,
  validateAndPrepareImage,
  validateImageFile,
} from "../image";

describe("Frontend Feature 4 — Image Validation & Compression Utils", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("rejects unsupported MIME types, empty files, and files exceeding 10 MB", () => {
    const svgFile = new File(["<svg></svg>"], "bad.svg", {
      type: "image/svg+xml",
    });
    expect(() => validateImageFile(svgFile)).toThrowError(ApiError);
    expect(() => validateImageFile(svgFile)).toThrowError(/JPEG, PNG ya WEBP/i);

    const emptyFile = new File([], "empty.jpg", { type: "image/jpeg" });
    expect(() => validateImageFile(emptyFile)).toThrowError(/empty/i);

    const hugeFile = new File([new Uint8Array(MAX_UPLOAD_BYTES + 1)], "huge.png", {
      type: "image/png",
    });
    expect(() => validateImageFile(hugeFile)).toThrowError(/10 MB/i);
  });

  it("computes aspect-preserving target dimensions capped at 1280px", () => {
    expect(computeTargetDimensions(2560, 1920, 1280)).toEqual({
      width: 1280,
      height: 960,
    });
    expect(computeTargetDimensions(800, 600, 1280)).toEqual({
      width: 800,
      height: 600,
    });
  });

  it("resizes large images via offscreen canvas to compressed JPEG and closes bitmap", async () => {
    const bitmapClose = vi.fn();
    vi.stubGlobal(
      "createImageBitmap",
      vi.fn().mockResolvedValue({
        width: 2560,
        height: 1280,
        close: bitmapClose,
      }),
    );

    const drawImage = vi.fn();
    const origCreateElement = document.createElement.bind(document);
    vi.spyOn(document, "createElement").mockImplementation((tagName: string) => {
      if (tagName === "canvas") {
        return {
          width: 0,
          height: 0,
          getContext: () => ({ drawImage }),
          toBlob: (cb: BlobCallback) =>
            cb(new Blob([new Uint8Array([0xff, 0xd8, 0xff])], { type: "image/jpeg" })),
        } as unknown as HTMLCanvasElement;
      }
      return origCreateElement(tagName);
    });

    const sourceFile = new File([new Uint8Array([0x89, 0x50, 0x4e, 0x47])], "strip.png", {
      type: "image/png",
    });
    const prepared = await validateAndPrepareImage(sourceFile);

    expect(prepared.type).toBe("image/jpeg");
    expect(prepared.name).toBe("strip.jpg");
    expect(drawImage).toHaveBeenCalledWith(expect.anything(), 0, 0, 1280, 640);
    expect(bitmapClose).toHaveBeenCalledTimes(1);
  });
});
