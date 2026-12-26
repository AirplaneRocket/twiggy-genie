// Helpers for Genie's mic button and spoken replies. Pure functions, so they can be unit tested.

const RECORDING_TYPES = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg"];

/** The first recording format this browser supports (Chrome/Firefox: webm, Safari: mp4). */
export function pickMimeType(isSupported: (type: string) => boolean): string | null {
  return RECORDING_TYPES.find((t) => isSupported(t)) ?? null;
}

/** Genie's markdown reply as plain words for the browser's speech voice. */
export function speakableText(markdown: string): string {
  return markdown
    .replace(/^#{1,6}\s*/gm, "")
    .replace(/^\s*[-*•]\s+/gm, "")
    .replace(/[*`]/g, "")
    .replace(/(^|\s)_+|_+(?=\s|$|[.,!?:])/g, "$1")
    .replace(/₹\s?/g, "rupees ")
    .replace(/\s+/g, " ")
    .trim();
}

export const MAX_RECORDING_SECONDS = 60;

type SpokenOption = { name: string; price: number; restaurant: string };

/** The option buttons as one sentence each, so a listener knows what they can pick. */
export function speakableOptions(options: SpokenOption[]): string {
  return options
    .map((o, i) => `Option ${i + 1}: ${o.name}, rupees ${o.price.toLocaleString("en-IN")}, from ${o.restaurant}.`)
    .join(" ");
}
