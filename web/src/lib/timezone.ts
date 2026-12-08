// Shared by build-time code and browser scripts (editions.ts reads the filesystem).
export const DISPLAY_TIMEZONE = "Asia/Kolkata";
export const DISPLAY_TIMEZONE_LABEL = "IST";

/**
 * "07:02 IST" from a UTC ISO timestamp, or "8 Dec, 14:10 IST" when the edition was
 * built on a later day (backfills). null for pre-V2 editions without a timestamp.
 */
export function formatUpdated(
  generatedAt: string | null | undefined,
  editionDate?: string
): string | null {
  if (!generatedAt) return null;
  const when = new Date(generatedAt);
  if (Number.isNaN(when.getTime())) return null;
  const time = when.toLocaleTimeString("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZone: DISPLAY_TIMEZONE,
  });
  const builtOn = when.toLocaleDateString("en-CA", { timeZone: DISPLAY_TIMEZONE });
  if (editionDate && builtOn !== editionDate) {
    const day = when.toLocaleDateString("en-GB", {
      day: "numeric",
      month: "short",
      timeZone: DISPLAY_TIMEZONE,
    });
    return `${day}, ${time} ${DISPLAY_TIMEZONE_LABEL}`;
  }
  return `${time} ${DISPLAY_TIMEZONE_LABEL}`;
}
