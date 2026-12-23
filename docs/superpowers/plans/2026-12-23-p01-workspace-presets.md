# P01 工作区预设与布局基础 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**验收状态**　[通过 · 2026-12-23](../../acceptance/P01/20261223-180527/report.md)。实现版本 `a768265`，验收档案 `c498e42`。

**Goal:** 让模块通过 manifest 声明工作区预设，用户可从首页和顶栏选择预设新建工作区，布局与面板初始状态以 v6 存档保存和恢复。

**Architecture:** 平台在 manifest v5 增加可选 `presets` 声明，由现有 JSON Schema 校验；shell 从 `kernel.definitions` 收集可用预设，把相对布局树转换为 Dockview 布局和 `ShellPanel[]`；首页与顶栏共用预设选择组件。预设只包含布局和面板初始状态，不包含资金、订单、会话或研究数据。

**Tech Stack:** Python 3.13、jsonschema、pytest；React、TypeScript、Dockview、vitest。

**Spec:** `docs/superpowers/plans/2026-12-23-tradera-workspaces.md`（第 2.2、2.9 节与第 8 节 P01）

## Global Constraints

- 所有界面文案和代码注释使用中文；技术标识符保持原样。
- 只支持 v6 工作区存档；不实现旧版存档兼容或迁移。
- 预设只能引用本模块面板或 `requires` 中模块的面板；不可用模块的面板不出现空入口。
- 预设只保存启动布局和面板初始状态；复制或删除工作区不复制资金、不回滚成交、不删除复盘档案。
- 平台代码不增加业务词汇；预设的发现、校验和布局转换放在 shell，不放在 Host 业务逻辑中。
- 每个任务先写失败测试，再实现，再运行相关测试；修改公开声明后运行契约检查和治理测试。

## Review Focus

- 预设引用未安装、未启用或未在 `requires` 中声明的模块面板：预设必须隐藏并给出原因，不能留下空面板。
- 预设声明格式错误：重复面板 ID、布局引用不存在的面板、缺少布局、权重非正数、未知方向，必须被 schema 或 resolver 拒绝。
- 空白预设：返回空面板、无 Dockview 布局、`activePanelId` 为空，不抛出异常。
- 嵌套布局：横向根节点加纵向子分支必须转换为 Dockview 可接受的交替方向结构，保存重开后保持尺寸和顺序。
- 预设面板初始状态：使用现有 `{ panelType, state }` 包络；模块收到初始状态，复制工作区不会因此复制业务数据。

## File Structure

- Modify: `contracts/manifest_v5.schema.json` — 增加 `presets` 与 `presetLayout` 定义。
- Modify: `sdk/ui/src/linkage.tsx` — 增加 `Manifest.presets` 及 TypeScript 类型。
- Modify: `web/src/shell/workspacePersistence.ts` — 增加按显式面板类型创建面板的 `panelFromType`，供预设和 `freshPanel` 共用。
- Create: `web/src/shell/workspacePresets.ts` — 预设类型、可用预设收集、布局树转 Dockview、构建 `ShellPanel[]`。
- Create: `web/src/shell/workspacePresets.test.ts` — 预设收集、过滤、布局转换和空白预设测试。
- Create: `web/src/shell/PresetChooser.tsx` — 首页和顶栏共用的预设选择列表。
- Modify: `web/src/shell/HomeWindow.tsx` — 首页“新建工作区”打开预设选择器，选择后打开新工作区。
- Modify: `web/src/shell/ShellMenus.tsx` — `WorkspaceLauncher` 展示预设并回调所选预设。
- Modify: `web/src/shell/WorkspaceFrame.tsx` — 顶栏“＋”按预设创建新工作区。
- Modify: `modules/chart/talyx.module.json`、`modules/quant/talyx.module.json`、`modules/agent/talyx.module.json`、`modules/developer/talyx.module.json` — 声明“看盘”“量化研究”“AI”“开发”预设。
- Modify: `tests/governance/test_manifests.py` — 增加预设 schema 和引用规则测试。

---

### Task 0: 建立 W 基线（修改代码前）

**Files:**
- Create: `docs/acceptance/P01/baseline/before.json`
- Create: `docs/acceptance/P01/baseline/after.json`（Task 4 完成后填写）

**Interfaces:**
- Consumes: 当前版本已有的股票、加密资产 Quant 样例和 `tests/unit/test_quant_b2_strategy_engine.py`。
- Produces: 可对比的 W 基线文件，字段包括 `version`、`commit`、`strategies`；每个策略记录 `market`、`symbol`、`strategy`、`params`、`dataDigest`、`orders`、`netPnl`。

- [x] **Step 1: 记录开发前基线**

在修改任何业务代码前，使用当前版本和固定 W 数据运行股票、加密资产代表性策略，记录真实结果到 `docs/acceptance/P01/baseline/before.json`。同时运行：

Run: `& .\.venv\Scripts\python.exe -B -m pytest tests/unit/test_quant_b2_strategy_engine.py -q`

Expected: PASS；把命令、通过数量、策略参数、数据摘要、订单数和净盈亏写入基线文件。

- [x] **Step 2: 提交基线**

```bash
git add docs/acceptance/P01/baseline/before.json
git commit -m "docs: record P01 W baseline before changes"
```

---

### Task 1: Manifest v5 预设声明

**Files:**
- Modify: `contracts/manifest_v5.schema.json`
- Modify: `sdk/ui/src/linkage.tsx`
- Test: `tests/governance/test_manifests.py`

**Interfaces:**
- Consumes: 现有 manifest v5 schema 校验 `host/catalog.py:read_manifest`。
- Produces: `presets` 数组，每项含 `id`、`title`、可选 `description`、`panels`、`layout`；`presetLayout` 为叶子 `{panel, weight?}` 或分支 `{orientation: "horizontal"|"vertical", children, weight?}`。

- [x] **Step 1: 写失败测试**

在 `tests/governance/test_manifests.py` 增加 `import pytest`，并添加：

```python
def test_manifest_presets_schema_accepts_valid_and_rejects_invalid():
    base = {"manifestVersion": 5, "id": "demo", "name": "Demo", "version": "1.0.0", "entries": {}}
    valid = {
        **base,
        "presets": [{
            "id": "desk",
            "title": "Desk",
            "panels": [{"id": "chart", "type": "chart.main"}],
            "layout": {"panel": "chart", "weight": 1},
        }],
    }
    Draft202012Validator(V5_SCHEMA).validate(valid)

    invalid = {
        **base,
        "presets": [{
            "id": "desk",
            "title": "Desk",
            "panels": [{"id": "chart", "type": "chart.main"}],
            "layout": {"orientation": "diagonal", "children": [{"panel": "chart"}]},
        }],
    }
    with pytest.raises(Exception):
        Draft202012Validator(V5_SCHEMA).validate(invalid)
```

- [x] **Step 2: 运行测试确认失败**

Run: `& .\.venv\Scripts\python.exe -B -m pytest tests/governance/test_manifests.py::test_manifest_presets_schema_accepts_valid_and_rejects_invalid -q`

Expected: FAIL，`presets` 被 `additionalProperties: false` 拒绝。

- [x] **Step 3: 修改 schema**

在 `contracts/manifest_v5.schema.json` 的根节点增加 `$defs.presetLayout`，并在根节点的 `properties` 对象中增加 `presets`（不能把 `presets` 直接放在根节点）。结构如下：

```json
{
  "$defs": {
    "presetLayout": {}
  },
  "properties": {
    "presets": {}
  }
}
```

`properties.presets` 的完整片段：

```json
"presets": {
  "type": "array",
  "maxItems": 20,
  "items": {
    "type": "object",
    "additionalProperties": false,
    "required": ["id", "title", "panels", "layout"],
    "properties": {
      "id": {"type": "string", "pattern": "^[a-z][a-z0-9-]{0,39}$"},
      "title": {"type": "string", "minLength": 1, "maxLength": 80},
      "description": {"type": "string", "maxLength": 500},
      "panels": {
        "type": "array",
        "minItems": 1,
        "items": {
          "type": "object",
          "additionalProperties": false,
          "required": ["id", "type"],
          "properties": {
            "id": {"type": "string", "pattern": "^[a-z][a-z0-9-]{0,39}$"},
            "type": {"type": "string", "pattern": "^[a-z][a-z0-9_]*\\.[a-z][a-z0-9_]*$"},
            "title": {"type": "string", "minLength": 1},
            "state": {}
          }
        }
      },
      "layout": {"$ref": "#/$defs/presetLayout"}
    }
  }
}
```

`$defs`：

```json
"$defs": {
  "presetLayout": {
    "oneOf": [
      {
        "type": "object",
        "additionalProperties": false,
        "required": ["panel"],
        "properties": {
          "panel": {"type": "string"},
          "weight": {"type": "number", "exclusiveMinimum": 0}
        }
      },
      {
        "type": "object",
        "additionalProperties": false,
        "required": ["orientation", "children"],
        "properties": {
          "orientation": {"enum": ["horizontal", "vertical"]},
          "children": {"type": "array", "minItems": 2, "items": {"$ref": "#/$defs/presetLayout"}},
          "weight": {"type": "number", "exclusiveMinimum": 0}
        }
      }
    ]
  }
}
```

- [x] **Step 4: 增加 TypeScript Manifest 类型**

在 `sdk/ui/src/linkage.tsx` 的 `Manifest` 接口增加：

```ts
export interface PresetPanelDecl {
  id: string;
  type: string;
  title?: string;
  state?: Json;
}
export interface PresetLayoutLeaf { panel: string; weight?: number }
export interface PresetLayoutBranch { orientation: "horizontal" | "vertical"; children: PresetLayout[]; weight?: number }
export type PresetLayout = PresetLayoutLeaf | PresetLayoutBranch;
export interface WorkspacePresetDecl {
  id: string;
  title: string;
  description?: string;
  panels: PresetPanelDecl[];
  layout: PresetLayout;
}
```

并在 `Manifest` 中增加 `presets?: WorkspacePresetDecl[];`。

- [x] **Step 5: 运行测试确认通过**

Run: `& .\.venv\Scripts\python.exe -B -m pytest tests/governance/test_manifests.py -q`

Expected: PASS。

- [x] **Step 6: 提交**

```bash
git add contracts/manifest_v5.schema.json sdk/ui/src/linkage.tsx tests/governance/test_manifests.py
git commit -m "feat: declare workspace presets in manifest v5"
```

---

### Task 2: 预设收集与布局构建

**Files:**
- Modify: `web/src/shell/workspacePersistence.ts`
- Create: `web/src/shell/workspacePresets.ts`
- Create: `web/src/shell/workspacePresets.test.ts`

**Interfaces:**
- Consumes: `FrontendKernel` 的 `definitions` 与 `panelType(type)`；`ShellPanel`。
- Produces:
  - `availablePresets(kernel: FrontendKernel): AvailablePreset[]`
  - `buildPresetWorkspace(preset: AvailablePreset, kernel: FrontendKernel, idFor?: (panel: PresetPanelDecl, index: number) => string): BuiltPreset`
  - `panelFromType(type: string, state?: unknown, title?: string): ShellPanel`（在 `workspacePersistence.ts` 导出）
  - `AvailablePreset` 含 `key`、`owner`、`id`、`title`、`description?`、`panels`、`layout: PresetLayout | null`
  - `BuiltPreset` 含 `panels: ShellPanel[]`、`dockLayout: SerializedDockview | null`、`activePanelId: string | null`

- [x] **Step 1: 写失败测试**

创建 `web/src/shell/workspacePresets.test.ts`：

```ts
import { describe, expect, it } from "vitest";
import { availablePresets, buildPresetWorkspace } from "./workspacePresets";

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
    const preset = availablePresets(kernel)[0];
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
    const preset = availablePresets(kernel)[0];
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
});
```

- [x] **Step 2: 运行测试确认失败**

Run: `npm.cmd --prefix web test -- src/shell/workspacePresets.test.ts`

Expected: FAIL，模块 `./workspacePresets` 不存在。

- [x] **Step 3: 在 `workspacePersistence.ts` 增加 `panelFromType`**

```ts
export function panelFromType(type: string, state: unknown = null, title?: string): ShellPanel {
  const kernel = platformRuntime().kernel;
  const declared = kernel.panelType(type);
  if (!declared) throw new Error(`Module panel '${type}' is not declared`);
  const owner = declared.owner;
  return {
    id: `${owner}-${crypto.randomUUID().slice(0, 8)}`,
    kind: `module:${owner}`,
    title: title?.trim() || declared.spec.title,
    state: { panelType: type, state },
  };
}
```

`freshPanel` 改为调用 `panelFromType(type, null, title)`，保留原有错误文案 `Module '${owner}' offers no panel to open`。

- [x] **Step 4: 实现 `workspacePresets.ts`**

```ts
export const BLANK_PRESET: AvailablePreset = {
  key: "platform.blank", owner: "platform", id: "blank", title: "空白", description: "从空布局开始",
  panels: [], layout: null,
};

export function availablePresets(kernel: FrontendKernel): AvailablePreset[] {
  // 从 kernel.definitions 读取 manifest.presets；跳过引用未知面板、非 requires 模块或布局不一致的预设。
  // 返回 BLANK_PRESET 在前，其余按 title 排序。
}

export function buildPresetWorkspace(
  preset: AvailablePreset,
  kernel: FrontendKernel,
  idFor: (panel: PresetPanelDecl, index: number) => string = defaultPanelId,
): BuiltPreset {
  // 为每个 panel 生成 ShellPanel；按 preset.layout 构造 Dockview SerializedDockview。
  // 沿用现有 grid.orientation 结构，根方向不放到 grid.root；子分支方向按 Dockview 规则交替。
}
```

实现细节：

- `availablePresets` 先校验 preset：`panel.id` 唯一；`panel.type` 的 owner 是自身或在 `requires` 中；`kernel.panelType(type)` 存在；布局中每个叶子引用的 panel 存在，且每个 panel 恰好出现一次。无效预设跳过，不返回。
- 可用性检查：预设所属模块和每个面板所属模块都必须 `definition.enabled === true`、`definition.state !== "failed"` 且 `definition.state !== "stopped"`、`kernel.modules.get(owner)?.ready === true`；跨模块面板的模块必须在 `requires` 中且可用。任一条件不满足时跳过整个预设，不能只因为 `panelType()` 有声明就显示。
- `buildPresetWorkspace` 对非空预设必须有布局；否则抛出 `Error("Preset layout is required")`。
- 布局根始终是 `branch`：单叶子布局自动包一层 `{ type: "branch", data: [leaf] }`，`grid.orientation` 默认 `"HORIZONTAL"`；不得把 leaf 直接作为 `grid.root`。
- 面板 ID 由 `idFor(panel, index)` 按面板实例生成；默认使用 `crypto.randomUUID` 保证同一类型多个实例 ID 唯一；`idFor` 返回重复 ID 时抛错。
- 布局叶子转 Dockview leaf：`{ type: "leaf", data: { views: [panelId], activeView: panelId, id: "group-N" } }`；分支转 `{ type: "branch", data: children }`，权重写入 `size`（归一化后乘以 1000 取整，至少 1）。
- 沿用现有 `defaultDockLayout` 的 `grid.orientation` 结构：`grid.orientation` 取根分支方向，不要把 `orientation` 放到 `grid.root`；`grid.width` 和 `grid.height` 为 1000；`panels` 映射来自 `ShellPanel` 的 `id`、`title`、`contentComponent: "module"`；`activeGroup` 为第一个叶子 group ID。
- 空白预设返回 `{ panels: [], dockLayout: null, activePanelId: null }`。

- [x] **Step 5: 运行测试确认通过**

Run: `npm.cmd --prefix web test -- src/shell/workspacePresets.test.ts src/shell/workspacePersistence.test.ts`

Expected: PASS。

- [x] **Step 6: 提交**

```bash
git add web/src/shell/workspacePersistence.ts web/src/shell/workspacePresets.ts web/src/shell/workspacePresets.test.ts
git commit -m "feat: resolve and build workspace presets"
```

---

### Task 3: 首页与顶栏共用预设选择

**Files:**
- Create: `web/src/shell/PresetChooser.tsx`
- Create: `web/src/shell/PresetChooser.test.tsx`
- Modify: `web/src/shell/HomeWindow.tsx`
- Modify: `web/src/shell/ShellMenus.tsx`
- Modify: `web/src/shell/WorkspaceFrame.tsx`

**Interfaces:**
- Consumes: `availablePresets`、`buildPresetWorkspace`、`AvailablePreset`、现有 `openNew` / `WorkspaceLauncher`。
- Produces: `PresetChooser({ presets, onPick, compact? })`；首页“新建工作区”和顶栏“＋”都调用同一预设列表。

- [x] **Step 1: 写失败测试**

创建 `web/src/shell/PresetChooser.test.tsx`：

```tsx
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { PresetChooser } from "./PresetChooser";

describe("PresetChooser", () => {
  it("renders a button with title and description for each preset", () => {
    const html = renderToStaticMarkup(createElement(PresetChooser, {
      presets: [{ key: "platform.blank", owner: "platform", id: "blank", title: "空白", description: "从空布局开始", panels: [], layout: null }],
      onPick: () => undefined,
    }));
    expect(html).toContain("talyx-preset-list");
    expect(html).toContain("空白");
    expect(html).toContain("从空布局开始");
  });
});
```

- [x] **Step 2: 运行测试确认失败**

Run: `npm.cmd --prefix web test -- src/shell/PresetChooser.test.tsx`

Expected: FAIL，`./PresetChooser` 模块尚不存在。

- [x] **Step 3: 创建 `PresetChooser.tsx`**

```tsx
import type { AvailablePreset } from "./workspacePresets";
import { t } from "./i18n";

export function PresetChooser({ presets, onPick, compact = false }: {
  presets: readonly AvailablePreset[];
  onPick: (preset: AvailablePreset) => void;
  compact?: boolean;
}) {
  return <div className={compact ? "talyx-preset-list is-compact" : "talyx-preset-list"} role="list" aria-label={t("Workspace presets")}>
    {presets.map(preset => <button type="button" role="listitem" key={preset.key}
      className="talyx-preset" onClick={() => onPick(preset)}>
      <span className="talyx-preset-title">{preset.title}</span>
      {preset.description && <span className="talyx-preset-desc">{preset.description}</span>}
      {!compact && <span className="talyx-preset-panels">{preset.panels.map(panel => panel.type).join(" · ")}</span>}
    </button>)}
  </div>;
}
```

样式使用现有 `HomeScreen.css` 的按钮和卡片 token；新增类只做布局，不引入新的颜色常量。

- [x] **Step 4: 修改 `HomeWindow.tsx`**

- `import { TxDialog } from "@talyx/sdk";`
- `import { availablePresets, buildPresetWorkspace, type AvailablePreset } from "./workspacePresets";`
- `import { PresetChooser } from "./PresetChooser";`
- 增加 `const [presetOpen, setPresetOpen] = useState(false);`
- 增加 `const presets = availablePresets(platformRuntime().kernel);`
- 增加 `const openPreset = (preset: AvailablePreset) => { setPresetOpen(false); const built = buildPresetWorkspace(preset, platformRuntime().kernel); open(null, preset.title, { workspaceId: crypto.randomUUID(), snapshotId: null, snapshotRevision: null, name: preset.title, panels: built.panels, activePanelId: built.activePanelId, dockLayout: built.dockLayout, changes: built.panels.length ? 1 : 0, savedChanges: 0 }); };`
- `HomeScreen` 的 `onNew` 改为 `() => setPresetOpen(true)`；`ManagerScreen` 的 `onCreate` 同样改为 `() => setPresetOpen(true)`。
- 在 `HomeWindow` 返回的 JSX 中增加：

```tsx
<TxDialog open={presetOpen} onOpenChange={setPresetOpen} title={t("New workspace")}>
  <PresetChooser presets={presets} onPick={openPreset} />
</TxDialog>
```

- 保留“空白”预设作为默认第一项；原有 `openNew(t("Untitled"))` 仅在无预设时作为兜底。

- [x] **Step 5: 修改 `ShellMenus.tsx` 的 `WorkspaceLauncher`**

- 增加 props：`presets: readonly AvailablePreset[]`、`onNewPreset: (preset: AvailablePreset) => void`。
- 移除只调用 `onNew()` 的单一“New workspace”按钮；在列表顶部渲染 `PresetChooser compact presets={presets} onPick={preset => act(() => onNewPreset(preset))}`。
- 保留搜索框、已保存工作区列表、错误/加载状态、复制/重命名/删除菜单。

- [x] **Step 6: 修改 `WorkspaceFrame.tsx`**

- `const presets = availablePresets(kernel);`
- `WorkspaceLauncher` 传 `presets={presets}`，并用 `onNewPreset` 替换 `onNew`：

```tsx
onNewPreset={preset => {
  const built = buildPresetWorkspace(preset, kernel);
  command({ kind: "open", snapshotId: null, name: preset.title, presentation: {
    workspaceId: crypto.randomUUID(), snapshotId: null, snapshotRevision: null, name: preset.title,
    panels: built.panels, activePanelId: built.activePanelId, dockLayout: built.dockLayout,
    changes: built.panels.length ? 1 : 0, savedChanges: 0,
  } });
}}
```

- [x] **Step 7: 运行前端测试和构建**

Run: `npm.cmd --prefix web test -- src/shell/workspacePresets.test.ts src/shell/workspacePersistence.test.ts`

Expected: PASS。

Run: `npm.cmd --prefix web run build`

Expected: PASS，无 TypeScript 错误。

- [x] **Step 8: 提交**

```bash
git add web/src/shell/PresetChooser.tsx web/src/shell/PresetChooser.test.tsx web/src/shell/HomeWindow.tsx web/src/shell/ShellMenus.tsx web/src/shell/WorkspaceFrame.tsx
git commit -m "feat: choose workspace presets from home and launcher"
```

---

### Task 4: 为现有模块声明预设

**Files:**
- Modify: `modules/chart/talyx.module.json`
- Modify: `modules/quant/talyx.module.json`
- Modify: `modules/agent/talyx.module.json`
- Modify: `modules/developer/talyx.module.json`
- Test: `tests/governance/test_manifests.py`

**Interfaces:**
- Consumes: Task 1 的 schema；Task 2 的预设解析。
- Produces: “看盘”（Chart + Market）、“量化研究”（Quant）、“AI”（Agent）、“开发”（Developer）四个官方预设；空白预设由 shell 提供。

- [x] **Step 1: 写失败测试**

在 `tests/governance/test_manifests.py` 增加：

```python
def test_official_presets_reference_only_own_or_required_modules():
    expected = {"chart": "watch", "quant": "research", "agent": "ai", "developer": "development"}
    for path in sorted(ROOT.glob("modules/*/talyx.module.json")):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        owner = manifest["id"]
        if owner in expected:
            ids = {preset["id"] for preset in manifest.get("presets", [])}
            assert expected[owner] in ids, f"{path} is missing preset {expected[owner]}"
        allowed = {owner, *manifest.get("requires", {})}
        panels = manifest.get("panels", {})
        for preset in manifest.get("presets", []):
            for panel in preset["panels"]:
                panel_owner, local = panel["type"].split(".", 1)
                assert panel_owner in allowed, f"{path} preset {preset['id']} references {panel['type']} without requires"
                if panel_owner == owner:
                    assert local in panels, f"{path} preset {preset['id']} references missing panel {panel['type']}"
```

- [x] **Step 2: 运行测试确认失败**

Run: `& .\.venv\Scripts\python.exe -B -m pytest tests/governance/test_manifests.py::test_official_presets_reference_only_own_or_required_modules -q`

Expected: FAIL，Chart、Quant、Agent、Developer 尚未声明对应预设。

- [x] **Step 3: 修改 Chart manifest**

在 `modules/chart/talyx.module.json` 根节点增加：

```json
"presets": [{
  "id": "watch",
  "title": "看盘",
  "description": "三图与行情列表并排，适合看盘和图表分析。",
  "panels": [
    {"id": "chart", "type": "chart.main"},
    {"id": "market", "type": "market.main"}
  ],
  "layout": {
    "orientation": "horizontal",
    "children": [
      {"panel": "chart", "weight": 0.7},
      {"panel": "market", "weight": 0.3}
    ]
  }
}]
```

- [x] **Step 4: 修改 Quant、Agent、Developer manifest**

`modules/quant/talyx.module.json`：

```json
"presets": [{
  "id": "research",
  "title": "量化研究",
  "description": "打开量化工作台，继续信号、配置、策略和 Notebook 研究。",
  "panels": [{"id": "quant", "type": "quant.workspace"}],
  "layout": {"panel": "quant"}
}]
```

`modules/agent/talyx.module.json`：

```json
"presets": [{
  "id": "ai",
  "title": "AI",
  "description": "打开 Agent 对话面板。",
  "panels": [{"id": "chat", "type": "agent.chat"}],
  "layout": {"panel": "chat"}
}]
```

`modules/developer/talyx.module.json`：

```json
"presets": [{
  "id": "development",
  "title": "开发",
  "description": "打开开发工作台。",
  "panels": [{"id": "main", "type": "developer.main"}],
  "layout": {"panel": "main"}
}]
```

- [x] **Step 5: 运行治理测试和契约检查**

Run: `& .\.venv\Scripts\python.exe -B -m pytest tests/governance/test_manifests.py -q`

Expected: PASS。

Run: `& .\.venv\Scripts\python.exe -B scripts/contracts/generate.py --check`

Expected: PASS（预设不改变模块代码契约）。

- [x] **Step 6: 提交**

```bash
git add modules/chart/talyx.module.json modules/quant/talyx.module.json modules/agent/talyx.module.json modules/developer/talyx.module.json tests/governance/test_manifests.py
git commit -m "feat: add official workspace presets"
```

---

### Task 5: 验收与证据

**Files:**
- Verify: `web/src/shell/workspacePresets.test.ts`
- Verify: `web/src/shell/workspacePersistence.test.ts`
- Verify: `tests/governance/test_manifests.py`
- Report: `docs/acceptance/P01/<batch>/report.md`

- [x] **Step 1: 运行自动化检查**

```powershell
& .\.venv\Scripts\python.exe -B -m pytest tests/governance/test_manifests.py tests/governance/test_boundaries.py tests/unit/platform/test_workspace_persistence.py -q
& .\.venv\Scripts\python.exe -B scripts/contracts/generate.py --check
npm.cmd --prefix web test -- src/shell/workspacePresets.test.ts src/shell/PresetChooser.test.tsx src/shell/workspacePersistence.test.ts
npm.cmd --prefix web run build
```

Expected: 全部 PASS。

- [x] **Step 2: 在真实应用逐项验收**

使用独立数据目录启动应用，按设计文档 P01 必测项操作：

1. 首页“新建工作区”打开预设选择器，确认只显示空白、看盘、量化研究、AI、开发。使用独立测试模块（仅声明面板和预设）验证：启用后其预设出现；禁用该测试模块后其预设不再显示且没有空面板。不要尝试禁用官方模块，Host 会拒绝。
2. 打开“看盘”预设，添加 Agent，将面板拖到右侧，修改分隔位置；保存、关闭、重开，核对面板、尺寸和活动标签。
3. 复制工作区并修改副本，确认原布局不变；在另一窗口打开量化工作区，确认原工作区未关闭。
4. 用损坏的 v6 存档验证明确错误，不自动修复或迁移；用合法 v6 存档验证打开和再次保存。
5. 重复运行 Task 0 的股票、加密资产策略，把结果写入 `docs/acceptance/P01/baseline/after.json`，与 `before.json` 对比订单数、净盈亏和数据摘要；填入报告和 `04-quant.png` 的基线运行记录。
6. 归档股票、加密资产固定测试数据及策略参数、开发前后基线、契约快照（`host/public/contract.json` 与各模块 `public/contract.json`）、自动化测试记录、四张必拍截图和验收报告。
7. 检查日志和界面没有异常；截图时保留完整窗口和模式标识。

- [x] **Step 3: 保存必拍截图和报告**

按设计文档 P01 清单保存 `01-presets.png`、`02-arranged.png`、`03-restored.png`、`04-quant.png`，复制 `docs/acceptance/report-template.md` 填写实际结果并链接截图。没有完整截图和测试记录时，P01 不标记通过。

- [x] **Step 4: 提交验收记录**

```bash
git add docs/acceptance/P01/<batch>/report.md docs/acceptance/P01/<batch>/*.png
git commit -m "docs: record P01 workspace presets acceptance"
```

---

## Self-Review

- **Spec coverage:** 设计文档 P01 的预设声明、首页/顶栏入口、保存恢复、复制、独立窗口、v6 存档和四张必拍图均有对应任务；旧版存档兼容按设计文档明确不做。
- **Step scan:** 每个任务先写测试或校验，再实现，再运行命令；没有“处理边界情况”这类空步骤。
- **Type consistency:** `AvailablePreset`、`BuiltPreset`、`PresetLayout`、`WorkspacePresetDecl` 在 Task 1、2、3 中使用同一命名；`panelFromType` 与 `freshPanel` 共用面板状态包络。
- **Review Focus:** 不可用面板、格式错误、空白预设、嵌套布局和初始状态包络均有测试。
- **Proportion:** 计划只固定 P01 需要的接口、测试和验收，不展开 P02–P10 的实现细节。
