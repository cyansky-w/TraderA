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

it("keeps the ticket locked on failed reporting until the next successful update", async()=>{
  const q = new SelectionQueue(async input=>{
    if(input.chartId==="failed") throw Error("offline");
    return {...input,workspaceId:"w",revision:input.sequence};
  });
  await q.send({panelId:"p",mountId:"old",chartId:"first"});
  const pending=q.send({panelId:"p",mountId:"next",chartId:"failed"});
  expect(q.pending).toBe(true);
  await pending;
  expect(q.pending).toBe(true);
  await q.send({panelId:"p",mountId:"next",chartId:"new",timeframe:"5m"});
  expect(q.pending).toBe(false);
  expect(q.snapshot?.chartId).toBe("new");
});
