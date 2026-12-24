import { expect, it } from "vitest";
import { SelectionQueue } from "./selection";

it("keeps a second switch pending until the latest acknowledgement", async () => {
  const q = new SelectionQueue(async input => ({ ...input, workspaceId: "w", revision: input.sequence }));
  const first = q.send({ panelId: "p", mountId: "m", chartId: "a" });
  const second = q.send({ panelId: "p", mountId: "m", chartId: "b" });
  await first;
  expect(q.pending).toBe(true);
  await second;
  expect(q.pending).toBe(false);
  expect(q.snapshot?.chartId).toBe("b");
});
