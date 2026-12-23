import { expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { ContractDetails } from "./ContractDetails";

it("shows the contract, provenance and dollar amounts", () => {
  const html = renderToStaticMarkup(<ContractDetails futures={{
    continuousSymbol: "MNQ", contractId: "MNQH2026", contractInstrumentId: "vi1_" + "1".repeat(64),
    multiplier: "2", tickSize: "0.25", tickValue: "0.50", feePerSide: "0.60",
    expiry: "2026-03-20T13:30:00Z", calendarId: "CME", sourceId: "futures_fixture",
    validFrom: "2025-12-14T23:00:00Z", validUntil: "2026-03-15T22:00:00Z", currency: "USD"
  }} />);
  for (const value of ["MNQH2026", "0.25", "0.50", "0.60", "USD", "CME", "futures_fixture"])
    expect(html).toContain(value);
});
