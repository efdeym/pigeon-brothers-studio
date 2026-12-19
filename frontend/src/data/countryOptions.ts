import { FALLBACK_COUNTRIES } from "./countries";

const PRIORITY = ["TR", "US", "IN", "GB", "FR", "KR", "JP", "ES", "IT", "DE"];
const NAMES: Record<string, string> = {
  TR: "Türkiye",
  US: "Hollywood (ABD)",
  IN: "Bollywood (Hindistan)",
  GB: "Birleşik Krallık",
  FR: "Fransa",
  KR: "Güney Kore",
  JP: "Japonya",
  ES: "İspanya",
  IT: "İtalya",
  DE: "Almanya",
};
const localizedCountryNames = new Intl.DisplayNames(["tr-TR"], { type: "region" });

export function countryOptions(countries?: { code: string; name: string; count: number }[] | null) {
  const entries = new Map(
    [...FALLBACK_COUNTRIES, ...(countries ?? [])].map((country) => [country.code, country]),
  );
  const preferred = PRIORITY.flatMap((code) => {
    const country = entries.get(code);
    return country ? [{ ...country, name: NAMES[code] }] : [];
  });
  const rest = [...entries.values()]
    .filter((country) => !PRIORITY.includes(country.code))
    .map((country) => ({
      ...country,
      name: localizedCountryNames.of(country.code) ?? country.name,
    }))
    .sort((a, b) => a.name.localeCompare(b.name, "tr-TR"));
  return [...preferred, ...rest];
}

export function normalizeSearch(value: string) {
  return value
    .toLocaleLowerCase("tr-TR")
    .replace(/ı/g, "i")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");
}
