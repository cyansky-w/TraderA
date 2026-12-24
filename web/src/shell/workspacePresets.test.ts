import { describe, expect, it } from "vitest";
import chartManifest from "../../../modules/chart/talyx.module.json";
import { availablePresets, buildPresetWorkspace, presetCatalog } from "./workspacePresets";
import { composeWorkspace, restoreWorkspace } from "./workspacePersistence";

const makeKernel = () => {
  const definitions = new Map([
    ["chart", { enabled: true, state: "ready", manifest: {
      panels: { main: { title: "Chart", launcher: true } },
      requires: { market: {} },
      presets: [{
        id: "watch", title: "看盘",
        panels: [{ id: "chart", type: "chart.main" }, { id: "market", type: "market.main" }],
        layout: { orientation: "horizontal", children: [
          { panel: "chart", weight: 0.7 }, { panel: "market", weight: 0.3 },
        ] },
      }],
    } }],
    ["market", { enabled: true, state: "ready", manifest: { panels: { main: { title: "Market", launcher: true } } } }],
    ["orphan", { enabled: true, state: "ready", manifest: {
      panels: { main: { title: "Orphan", launcher: true } },
      presets: [{ id: "bad", title: "Bad", panels: [{ id: "x", type: "chart.main" }], layout: { panel: "x" } }],
    } }],
  ]);
  const modules = new Map([...definitions.keys()].map(id => [id, { ready: true }]));
  const kernel = {
    definitions,
    modules,
    panelType(type: string) {
      const [owner, local] = type.split(".");
      const spec = (definitions.get(owner)?.manifest.panels as Record<string, unknown> | undefined)?.[local];
      return spec ? { owner, spec } : undefined;
    },
  };
  return kernel as any;
};

describe("workspace presets", () => {
  it("passes the real watch preset to one Chart and keeps Market alongside", () => {
    const kernel = makeKernel();
    kernel.definitions.get("chart").manifest = chartManifest;
    const preset = availablePresets(kernel).find(item => item.key === "chart.watch")!;
    const built = buildPresetWorkspace(preset, kernel, panel => panel.id);
    expect(built.panels.map(p => p.kind)).toEqual(["module:chart", "module:market"]);
    expect(built.panels[0].state).toMatchObject({ panelType: "chart.main",
      state: { preset: "three-chart", timeframes: ["1m", "30m", "5m"] } });
  });
  it("lists the blank preset first and hides presets that reference unavailable panels", () => {
    const presets = availablePresets(makeKernel());
    expect(presets.map(preset => preset.key)).toEqual(["platform.blank", "chart.watch"]);
  });

  it("builds panels with the existing state envelope and a horizontal Dockview layout", () => {
    const kernel = makeKernel();
    const preset = availablePresets(kernel).find(item => item.key === "chart.watch")!;
    const built = buildPresetWorkspace(preset, kernel, (panel, index) => `${panel.id}-${index}`);
    expect(built.panels.map(panel => [panel.id, panel.kind, panel.title, panel.state])).toEqual([
      ["chart-0", "module:chart", "Chart", { panelType: "chart.main", state: null }],
      ["market-1", "module:market", "Market", { panelType: "market.main", state: null }],
    ]);
    expect(built.activePanelId).toBe("chart-0");
    expect(built.dockLayout?.grid.root.type).toBe("branch");
    expect((built.dockLayout?.grid.root.data as unknown[]).length).toBe(2);
    expect(Object.keys(built.dockLayout?.panels ?? {})).toEqual(["chart-0", "market-1"]);
  });

  it("returns an empty workspace for the blank preset", () => {
    const kernel = makeKernel();
    const built = buildPresetWorkspace(availablePresets(kernel)[0], kernel);
    expect(built).toEqual({ panels: [], dockLayout: null, activePanelId: null });
  });

  it("hides presets when the owner module is disabled, failed or not ready", () => {
    const kernel = makeKernel();
    kernel.definitions.get("chart").enabled = false;
    expect(availablePresets(kernel).map(preset => preset.key)).toEqual(["platform.blank"]);
    kernel.definitions.get("chart").enabled = true;
    kernel.definitions.get("chart").state = "failed";
    expect(availablePresets(kernel).map(preset => preset.key)).toEqual(["platform.blank"]);
    kernel.definitions.get("chart").state = "ready";
    kernel.modules.get("market").ready = false;
    expect(availablePresets(kernel).map(preset => preset.key)).toEqual(["platform.blank"]);
  });

  it("wraps a single-panel layout in a branch root", () => {
    const kernel = makeKernel();
    const preset = availablePresets(kernel)[1];
    const built = buildPresetWorkspace({
      ...preset,
      panels: [{ id: "q", type: "market.main" }],
      layout: { panel: "q" },
    }, kernel, (panel, index) => `${panel.id}-${index}`);
    expect(built.dockLayout?.grid.root.type).toBe("branch");
    expect((built.dockLayout?.grid.root.data as unknown[]).length).toBe(1);
  });

  it("converts a nested vertical branch for a three-panel layout", () => {
    const kernel = makeKernel();
    const preset = availablePresets(kernel)[1];
    const built = buildPresetWorkspace({ ...preset, panels: [
      { id: "a", type: "chart.main" }, { id: "b", type: "market.main" }, { id: "c", type: "chart.main" },
    ], layout: { orientation: "horizontal", children: [
      { panel: "a", weight: 0.6 },
      { orientation: "vertical", children: [{ panel: "b", weight: 0.5 }, { panel: "c", weight: 0.5 }], weight: 0.4 },
    ] } }, kernel, (panel, index) => `${panel.id}-${index}`);
    const root = built.dockLayout!.grid.root as { type: string; data: Array<{ type: string; data?: unknown }> };
    expect(root.type).toBe("branch");
    expect(root.data[1].type).toBe("branch");
    expect(root.data[1].data).toHaveLength(2);
    expect(new Set(built.panels.map(panel => panel.id)).size).toBe(3);
  });

  it("拒绝重复实例、丢失面板和无效布局，并解释缺失的依赖", () => {
    const kernel = makeKernel();
    const preset = availablePresets(kernel)[1];
    expect(() => buildPresetWorkspace(preset, kernel, () => "same")).toThrow();
    expect(() => buildPresetWorkspace({ ...preset, layout: null }, kernel)).toThrow();
    const source = kernel.definitions.get("chart").manifest.presets[0];
    kernel.definitions.delete("market");
    expect(presetCatalog(kernel).issues.join()).toContain("market");
    const fresh = makeKernel();
    const manifest = fresh.definitions.get("chart").manifest;
    for (const bad of [
      { panels: [source.panels[0], source.panels[0]] },
      { layout: { panel: "chart" } }, { layout: { panel: "missing" } },
      { layout: { orientation: "horizontal", children: [{ panel: "chart" }, { panel: "chart" }] } },
    ]) {
      manifest.presets = [{ ...source, ...bad }];
      expect(availablePresets(fresh).map(item => item.key)).toEqual(["platform.blank"]);
    }
  });

  it("保存重开保持尺寸、活动面板和独立初始状态，损坏的 v6 根节点明确报错", () => {
    const kernel = makeKernel();
    const preset = availablePresets(kernel)[1];
    preset.panels[0].state = { interval: 15 };
    const built = buildPresetWorkspace(preset, kernel);
    const saved = composeWorkspace({ ...built, name: "布局", workspaceId: "test", snapshotId: null,
      snapshotRevision: null, changes: 1, savedChanges: 0 }, built.dockLayout, () => null);
    const restored = restoreWorkspace(saved);
    expect(restored.dockLayout!.grid).toMatchObject({ orientation: "HORIZONTAL", root: { data: [{ size: 700 }, { size: 300 }] } });
    expect(restored.activePanelId).toBe(built.panels[0].id);
    expect(restored.panels[0].state).toEqual({ panelType: "chart.main", state: { interval: 15 } });
    expect(() => restoreWorkspace({ ...saved, layout: { ...saved.layout, grid: {} } })).toThrow();
    for (const data of [[], [null], [{ type: "leaf", data: { id: "g", views: ["unknown"] } }]]) {
      const grid = { ...saved.layout.grid, root: { type: "branch", data } };
      expect(() => restoreWorkspace({ ...saved, layout: { ...saved.layout, grid } })).toThrow();
    }
  });
});

import tradingManifest from "../../../modules/trading/talyx.module.json";

it("builds the day desk with one launcher, hides it when Chart is missing", () => {
  const kernel = makeKernel();
  kernel.definitions.set("trading", {enabled:true, state:"ready",manifest:tradingManifest});
  kernel.modules.set("trading",{ready:true});
  const preset = availablePresets(kernel).find(p => p.key === "trading.day-trading")!;
  expect(buildPresetWorkspace(preset,kernel).panels.map(p => p.kind)).toEqual(["module:chart","module:trading","module:trading"]);
  kernel.definitions.delete("chart");
  expect(presetCatalog(kernel).issues.join(" ")).toContain("日内交易");
});

it.each(["disabled","failed","starting"])("hides day trading for a %s chart", state=>{
  const kernel=makeKernel();
  kernel.definitions.set("trading",{enabled:true,state:"ready",manifest:tradingManifest});
  kernel.modules.set("trading",{ready:true});
  kernel.definitions.get("chart").enabled=state!=="disabled";
  kernel.definitions.get("chart").state=state;
  kernel.modules.get("chart").ready=false;
  expect(availablePresets(kernel).some(p=>p.key==="trading.day-trading")).toBe(false);
  expect(presetCatalog(kernel).issues.join(" ")).toContain("chart");
});
