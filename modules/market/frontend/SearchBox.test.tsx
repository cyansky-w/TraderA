import { expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import type { ModuleContext } from "@talyx/sdk";
import { SearchBox, searchRequest } from "./SearchBox";

it("offers Futures as a category and browses without an empty query", () => {
  const html = renderToStaticMarkup(<SearchBox ctx={{} as ModuleContext} props={{}} onSelected={() => {}} />);
  expect(html).toMatch(/role="tab"[^>]*>Futures</);
  expect(searchRequest({}, " ", "", "", ["a"], null)).toEqual({ limit: 12, cursor: null, recentIds: ["a"] });
  expect(searchRequest({}, "", "future", "", [], "page2")).toMatchObject({ marketType: "future", cursor: "page2" });
  expect(searchRequest({}, " MNQ ", "future", "", ["a"], null)).toEqual({
    query: "MNQ", limit: 50, cursor: null, marketType: "future",
  });
});

it.each([["", null], ["", "page2"], ["MNQ", null], ["NDX", null]])(
  "limits Indices to cash indices for query %s and cursor %s", (query, cursor) => {
    expect(searchRequest({}, query, "index", "", ["recent-future"], cursor)).toMatchObject({
      assetClass: ["index"], marketType: "spot", cursor,
    });
  },
);

it("preserves scope and never browses unrestricted results for trading or demo searches", () => {
  expect(searchRequest({ environment: "demo" }, "", "", "", [], null)).toBeNull();
  expect(searchRequest({ constraint: { venueId: "okx", products: ["swap"], environment: "production",
    revision: 1, instrumentIds: [], adapterIds: [] } }, "", "", "", [], null)).toBeNull();
  expect(searchRequest({ venues: ["okx"] }, "btc", "crypto", "spot", [], null)).toMatchObject({
    venue: ["okx"], query: "btc", assetClass: ["crypto", "tokenized_equity"], marketType: "spot",
  });
  expect(searchRequest({}, "", "equity", "swap", [], null)).not.toHaveProperty("marketType");
});
