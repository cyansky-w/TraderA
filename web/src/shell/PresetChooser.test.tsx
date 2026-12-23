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
