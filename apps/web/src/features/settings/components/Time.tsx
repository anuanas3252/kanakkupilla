// A date and time as the app shows them: "10 Dec 2026, 13:30" (DESIGN 14). Time zone settings come
// with the settings page of a later milestone, so this uses the time zone of the browser.
const FORMAT = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short" });

export function formatTime(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? "Unknown" : FORMAT.format(date);
}

// The time as text, with the exact instant for machines. A value from the API is never markup.
export function Time({ value }: { value: string }) {
  return <time dateTime={value}>{formatTime(value)}</time>;
}
