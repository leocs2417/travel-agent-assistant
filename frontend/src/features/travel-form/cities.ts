import cities from "../../../../backend/app/domain/data/cities.json";
import index from "./destination-index.json";

const aliases: Record<string, string[]> = cities.aliases;

export function cityChoices(value: string): string[] {
  const name = value.trim();
  return Object.hasOwn(aliases, name) ? aliases[name] : [];
}

type SearchTerms = { province: string; pinyin: string[]; initials: string[] };
const searchIndex: Record<string, SearchTerms> = index;
const names = new Map<string, string[]>();
for (const [city] of Object.entries(cities.targets).sort((a, b) =>
  a[1].code.localeCompare(b[1].code),
)) {
  names.set(city, [city]);
}
for (const [alias, targets] of Object.entries(aliases)) {
  for (const city of targets) names.get(city)?.push(alias);
}

export const destinationsByProvince = new Map<string, string[]>();
for (const city of names.keys()) {
  const province = searchIndex[city]?.province;
  if (!province) continue;
  const group = destinationsByProvince.get(province) ?? [];
  group.push(city);
  destinationsByProvince.set(province, group);
}

export const popularDestinations = [
  "北京",
  "上海",
  "广州",
  "成都",
  "重庆",
  "杭州",
  "西安",
  "厦门",
  "三亚",
  "大连",
];

export function matchesDestination(query: string, city: string) {
  const term = query.trim();
  const index = searchIndex[city];
  if (!index || !names.has(city)) return false;
  if (!term) return true;
  const pinyin = term
    .toLowerCase()
    .replaceAll("ü", "v")
    .replace(/[\s'-]/g, "");
  return (
    index.province.includes(term) ||
    names.get(city)?.some((name) => name.includes(term)) ||
    (!!pinyin &&
      (index.pinyin.some((name) => name.startsWith(pinyin)) ||
        index.initials.some((name) => name.startsWith(pinyin))))
  );
}
