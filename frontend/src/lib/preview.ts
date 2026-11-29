import "server-only";

export function previewEnabled(value: string | string[] | undefined): boolean {
  return (
    process.env.NODE_ENV === "development" &&
    process.env.TRAVEL_UI_PREVIEW === "1" &&
    value === "1"
  );
}
