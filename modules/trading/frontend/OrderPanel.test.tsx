import { expect, it } from "vitest";
import { canSubmit } from "./api";

it("rejects stale terms and blocks a second submit", () => {
  const ready = { selected: 7, termsRevision: 7, active: true, pending: false };
  expect(canSubmit(ready)).toBe(true);
  expect(canSubmit({ ...ready, reason:"行情中断" })).toBe(false);
  expect(canSubmit({ ...ready, termsRevision: 6 })).toBe(false);
  expect(canSubmit({ ...ready, pending: true })).toBe(false);
  expect(canSubmit({ ...ready, selected: null })).toBe(false);
});

import { confirmed } from "./api";

it("retries the frozen request only for a timeout",async()=>{
  let n=0;
  expect(await confirmed(async()=>{if(!n++) throw {code:"timeout"};return "original";})).toBe("original");
  expect(n).toBe(2);
  await expect(confirmed(async()=>{throw Error("stale");})).rejects.toThrow("stale");
});
