import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ModuleContext } from "@talyx/sdk";
import { initialLayout, panelStateOf, acceptChartTarget } from "../module";
import { closeChart, commit, createChart, store, workspaceChartCount } from "../store";
import { threeChartLayout } from "./presetLayout";

const client = vi.hoisted(() => ({
  read_source: vi.fn(), read_coverage: vi.fn(), read_series: vi.fn(),
  "instruments.get": vi.fn(), "instruments.terms": vi.fn(),
}));
vi.mock("../../../market/public/ts/types", () => ({createClient: () => client}));
vi.mock("../store", async importOriginal => ({
  ...await importOriginal<typeof import("../store")>(),
  createChart: vi.fn(), closeChart: vi.fn(), opensChart: () => true,
  workspaceChartCount: vi.fn(), commit: vi.fn(),
}));
const preset = {version: 1, preset: "three-chart", symbol: "okx:BTC/USDT", timeframes: ["1m", "30m", "5m"]};
const ctx = {initialState: preset} as unknown as ModuleContext;

describe("watch initialization", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(workspaceChartCount).mockReturnValue(0);
    client.read_source.mockResolvedValue({sources: [], nextCursor: null});
    client.read_coverage.mockResolvedValue({rows: [["local"]], columns: [{name:"instrumentId"}]});
    client["instruments.get"].mockImplementation(({symbols}) => ({items: [{instrument: {
      instrumentId: symbols[0], calendarId: "24_7", adjustmentEligible: false,
    }}]}));
    client.read_series.mockResolvedValue({columns: {time: ["1"]}});
  });

  it("resolves the explicit Binance perpetual even with no local history or an installed CME fixture", async () => {
    client.read_source.mockResolvedValue({sources:[{enabled:true,source:{sourceId:"futures_fixture"}}]});
    client.read_coverage.mockResolvedValue({rows:[],columns:[]});
    const {watchInstrument} = await import("./watchInstrument");
    const symbol = "binance:BTC/USDT:USDT";
    expect(await watchInstrument(ctx,symbol)).toMatchObject({instrumentId:symbol});
  });

  it("rejects daily-only and missing aggregated history before opening charts", async () => {
    client.read_series.mockImplementation(({series}) => ({columns: {time: series.timeframe === "1m" ? ["1"] : []}}));
    await expect(initialLayout(ctx)).rejects.toBeDefined();
    expect(createChart).not.toHaveBeenCalled();
    expect(panelStateOf("absent", preset)).toEqual(preset);
  });

  it("does not silently fall back if an enabled sample on page two is unavailable", async () => {
    client.read_source.mockResolvedValueOnce({sources: [], nextCursor: "two"})
      .mockResolvedValueOnce({sources: [{enabled:true,source:{sourceId:"futures_fixture"}}]});
    client["instruments.get"].mockResolvedValue({items: []});
    await expect(initialLayout(ctx)).rejects.toBeDefined();
    expect(client["instruments.get"]).toHaveBeenCalledTimes(1);
    expect(client["instruments.get"]).toHaveBeenCalledWith({symbols: ["xcme:MNQ"]});
  });

  it("closes partial charts and allows retry", async () => {
    const make = vi.mocked(createChart);
    make.mockResolvedValueOnce("failed-first").mockRejectedValueOnce(new Error("second"));
    await expect(initialLayout(ctx)).rejects.toThrow("second");
    expect(closeChart).toHaveBeenCalledWith("failed-first");
    make.mockResolvedValueOnce("a").mockResolvedValueOnce("b").mockResolvedValueOnce("c");
    expect((await initialLayout(ctx)).charts).toEqual(["a","b","c"]);
  });

  it("checks capacity before opening charts", async () => {
    vi.mocked(workspaceChartCount).mockReturnValue(6);
    await expect(initialLayout(ctx)).rejects.toBeDefined();
    expect(createChart).not.toHaveBeenCalled();
  });

  it("links only unlocked symbols and preserves their intervals", () => {
    const layout = threeChartLayout(["a","b","c"]);
    layout.lockedCharts = { b: true };
    store.setState({layouts:{test:layout}});
    try {
      expect(acceptChartTarget(ctx, "test", "instrument:xcme:MES")).toBe(true);
      expect(vi.mocked(commit).mock.calls.map(call => call[1])).toEqual(["a","c"]);
      expect(vi.mocked(commit).mock.calls[0][2]).toEqual([{type:"selection.set",instrumentId:"xcme:MES"}]);
    } finally { store.setState({layouts:{}}); }
  });
});
