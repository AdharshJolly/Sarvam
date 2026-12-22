import { GLOSSARY } from "@contracts/glossary";
import type { Phase } from "@contracts/types";
import type { ReadingMode } from "./readingMode";

/** Plain name of a lifecycle step ("Checking quotes"); an unknown value is shown as given. */
export function phaseName(p: Phase): string {
  const rows = GLOSSARY.phase as Record<string, { label: string }>;
  return rows[p]?.label ?? p;
}

export function phaseHint(p: Phase): string {
  const rows = GLOSSARY.phase as Record<string, { meaning: string }>;
  return rows[p]?.meaning ?? "";
}

/**
 * Activity-timeline label for an event type. Simple mode reads the plain glossary wording; Detailed
 * keeps the technical uppercase form ("CLAIM VERIFIED") so the log can be matched to the event names.
 */
export function eventLabel(type: string, mode: ReadingMode): string {
  const rows = GLOSSARY.event as Record<string, { label: string }>;
  if (mode === "detailed" || !rows[type]) return type.replace(/[._]/g, " ").toUpperCase();
  return rows[type].label;
}

export function eventHint(type: string): string {
  const rows = GLOSSARY.event as Record<string, { meaning: string }>;
  return rows[type]?.meaning ?? "";
}

const FAIL_REASONS: Record<string, string> = {
  provider_text_fallback: "Read from the search engine's copy; the site refused us",
  timeout: "The site took too long",
  too_many_redirects: "Too many redirects",
  ssrf_blocked: "Blocked for safety",
  too_large: "Page too large",
  dns_failure: "Address not found",
  connection_error: "Could not connect",
  unsupported_type: "File type not supported",
  http_401: "Sign-in required",
  http_403: "Site refused access",
  http_404: "Page not found",
  http_429: "Site is rate limiting",
};

/** A source's stored failure code in words; unknown codes are shown as they are, never hidden. */
export function failReasonText(code: string): string {
  return FAIL_REASONS[code] ?? (/^http_5\d\d$/.test(code) ? "The site had an error" : code);
}
