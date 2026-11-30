import cities from "../../../../backend/app/domain/data/cities.json";

const aliases: Record<string, string[]> = cities.aliases;

export function cityChoices(value: string): string[] {
  const name = value.trim();
  return Object.hasOwn(aliases, name) ? aliases[name] : [];
}
