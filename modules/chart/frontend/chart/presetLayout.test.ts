import { describe, expect, it } from "vitest";
import { isThreeChartPreset, threeChartLayout } from "./presetLayout";

describe("three chart layout", () => {
  it("uses 3l with linked symbol and crosshair and independent intervals", () => {
    const layout = threeChartLayout(["a", "b", "c"]);
    expect(layout.arrangement).toBe("3l");
    expect(layout.charts).toEqual(["a", "b", "c"]);
    expect(layout.active).toBe("a");
    expect(layout.sync.symbol).toBe(true);
    expect(layout.sync.crosshair).toBe(true);
    expect(layout.sync.interval).toBe(false);
    expect(layout.sync.time).toBe(false);
    expect(layout.sync.dateRange).toBe(false);
  });

  it("distinguishes ThreeChartPreset from saved PanelState", () => {
    expect(isThreeChartPreset({ version: 1, preset: "three-chart", symbol: "okx:BTC/USDT", timeframes: ["1m", "30m", "5m"] })).toBe(true);
    expect(isThreeChartPreset({ version: 1, layout: { arrangement: "1", charts: ["a"], active: "a" }, revisions: {} })).toBe(false);
  });
});
