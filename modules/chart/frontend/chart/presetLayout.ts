import { DEFAULT_FAVORITES, withLayoutDefaults, type Layout } from "../store";

export interface ThreeChartPreset {
  version: 1;
  preset: "three-chart";
  symbol: string;
  timeframes: [string, string, string];
}
export function isThreeChartPreset(value: unknown): value is ThreeChartPreset {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  const v = value as Partial<ThreeChartPreset>;
  return v.version === 1 && v.preset === "three-chart" && typeof v.symbol === "string"
    && !!v.symbol.trim() && Array.isArray(v.timeframes) && v.timeframes.length === 3
    && v.timeframes.every(tf => typeof tf === "string" && /^[1-9]\d*m$/.test(tf));
}
export function threeChartLayout(charts: [string, string, string]): Layout {
  return withLayoutDefaults({ arrangement: "3l", charts, active: charts[0],
    sync: { symbol: true, interval: false, crosshair: true, time: false, dateRange: false,
      drawings: false, replay: false, timeZone: false }, favorites: DEFAULT_FAVORITES });
}
