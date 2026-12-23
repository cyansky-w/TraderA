import { TxIcon } from "@talyx/sdk";
import { ModuleIcon } from "./ModuleIcon";
import type { AvailablePreset } from "./workspacePresets";
import "./PresetChooser.css";

export function PresetChooser({ presets, issues = [], onPick, compact = false }: {
  presets: readonly AvailablePreset[];
  issues?: readonly string[];
  onPick: (preset: AvailablePreset) => void;
  compact?: boolean;
}) {
  return <div className={compact ? "talyx-preset-list is-compact" : "talyx-preset-list"} role="group" aria-label="工作区预设">
    {presets.map(preset => <button type="button" key={preset.key} className="talyx-preset"
      aria-label={preset.title} title={compact ? preset.description : undefined} onClick={() => onPick(preset)}>
      <span className="talyx-preset-icon">{preset.panels.length
        ? <ModuleIcon module={preset.owner} /> : <TxIcon name="plus" />}</span>
      <span className="talyx-preset-copy"><strong>{preset.title}</strong>
        {!compact && preset.description && <span>{preset.description}</span>}
      </span>
      {preset.panels.length > 0 && <span className="talyx-preset-panels">
        {preset.panels.map(panel => panel.title || panel.type.split(".")[0]).join(" · ")}
      </span>}
      <TxIcon name="chevron" />
    </button>)}
    {issues.length > 0 && <details><summary>部分预设不可用（{issues.length}）</summary>
      {issues.map((reason, i) => <div key={i}>{reason}</div>)}</details>}
  </div>;
}
