import type { PresetLayout, PresetLayoutBranch, PresetPanelDecl, WorkspacePresetDecl } from "@talyx/sdk";
import type { SerializedDockview } from "dockview-react";
import type { FrontendKernel } from "../kernel/registry";
import type { WorkspaceState } from "./workspaceChanges";
import { defaultDockLayout, panelFromType } from "./workspacePersistence";

export interface AvailablePreset extends Omit<WorkspacePresetDecl, "layout"> {
  key: string;
  owner: string;
  layout: PresetLayout | null;
}
type BuiltPreset = Pick<WorkspaceState, "panels" | "activePanelId" | "dockLayout">;
const blank: AvailablePreset = { key: "platform.blank", id: "blank", owner: "platform", title: "空白",
  description: "从空布局开始，自由添加面板。", panels: [], layout: null };

function availability(kernel: FrontendKernel, owner: string) {
  const definition = kernel.definitions.get(owner);
  if (!definition) return `未安装模块 ${owner}`;
  if (!definition.enabled) return `模块 ${owner} 已禁用`;
  if (definition.state === "failed" || definition.state === "stopped" || !kernel.modules.get(owner)?.ready)
    return `模块 ${owner} 尚未就绪`;
}

function issue(kernel: FrontendKernel, preset: AvailablePreset) {
  const { owner, panels, layout } = preset;
  const unavailable = availability(kernel, owner);
  if (unavailable) return unavailable;
  if (!layout || !panels.length) return "缺少预设布局";
  const requires = kernel.definitions.get(owner)!.manifest.requires ?? {};
  const ids = new Set<string>();
  for (const panel of panels) {
    if (ids.has(panel.id)) return "面板编号重复";
    ids.add(panel.id);
    const target = panel.type.split(".")[0];
    if (target !== owner && !Object.hasOwn(requires, target)) return `未声明依赖 ${target}`;
    const reason = availability(kernel, target);
    if (reason) return reason;
    const declared = kernel.panelType(panel.type);
    if (!declared || (target !== owner && declared.spec.visibility === "private")) return `无法使用面板 ${panel.type}`;
  }
  const visit = (node: PresetLayout): boolean => "panel" in node ? ids.delete(node.panel) : node.children.every(visit);
  if (!visit(layout) || ids.size) return "布局与面板不匹配";
}

export function presetCatalog(kernel: FrontendKernel) {
  const presets: AvailablePreset[] = [], issues: string[] = [];
  for (const [owner, { manifest }] of kernel.definitions) {
    const seen = new Set<string>();
    for (const item of manifest.presets ?? []) {
      const preset = { ...item, owner, key: `${owner}.${item.id}` };
      const reason = seen.has(item.id) ? "预设编号重复" : issue(kernel, preset);
      if (reason) issues.push(`${item.title} · ${reason}`);
      else presets.push(preset);
      seen.add(item.id);
    }
  }
  return { presets: [blank, ...presets.sort((a, b) => a.title.localeCompare(b.title, "zh-CN"))], issues };
}

export function availablePresets(kernel: FrontendKernel) {
  return presetCatalog(kernel).presets;
}

// Dockview 每层方向交替，同向嵌套时将子节点按相对权重合并到当前层。
function childrenOf(branch: PresetLayoutBranch, size = 1000): { node: PresetLayout; size: number }[] {
  const total = branch.children.reduce((sum, child) => sum + (child.weight ?? 1), 0);
  return branch.children.flatMap(node => {
    const part = size * (node.weight ?? 1) / total;
    return "children" in node && node.orientation === branch.orientation
      ? childrenOf(node, part) : [{ node, size: Math.max(1, Math.round(part)) }];
  });
}

export function buildPresetWorkspace(preset: AvailablePreset, kernel: FrontendKernel,
  idFor?: (panel: PresetPanelDecl, index: number) => string): BuiltPreset {
  if (preset.key === blank.key && !preset.panels.length && !preset.layout)
    return { panels: [], activePanelId: null, dockLayout: null };
  const problem = issue(kernel, preset);
  if (problem || !preset.layout) throw new Error(problem ?? "缺少预设布局");
  const panels = preset.panels.map((source, i) => {
    const panel = panelFromType(source.type, source.state, source.title, kernel);
    if (idFor) panel.id = idFor(source, i);
    return panel;
  });
  if (new Set(panels.map(panel => panel.id)).size !== panels.length) throw new Error("面板实例编号重复");
  const dockLayout = defaultDockLayout(panels);
  const ids = new Map(preset.panels.map(({ id }, index) => [id, panels[index].id]));
  const root: PresetLayoutBranch = "panel" in preset.layout
    ? { orientation: "horizontal", children: [preset.layout] } : preset.layout;
  let group = 0, activePanelId: string | null = null;
  type Node = SerializedDockview["grid"]["root"];
  const branch = (layout: PresetLayoutBranch): Node => ({
    type: "branch", data: childrenOf(layout).map(({ node, size }): Node => {
      if ("children" in node) return { ...branch(node), size };
      const id = ids.get(node.panel)!;
      activePanelId ??= id;
      return { type: "leaf", size, data: { id: `group-${group++}`, views: [id], activeView: id } };
    }),
  });
  dockLayout.grid.orientation = root.orientation.toUpperCase() as SerializedDockview["grid"]["orientation"];
  dockLayout.grid.root = branch(root);
  return { panels, activePanelId, dockLayout };
}

export function presetPresentation(preset: AvailablePreset, kernel: FrontendKernel): WorkspaceState {
  const built = buildPresetWorkspace(preset, kernel);
  return { ...built, name: preset.title, workspaceId: crypto.randomUUID(), snapshotId: null,
    snapshotRevision: null, changes: built.panels.length ? 1 : 0, savedChanges: 0 };
}
