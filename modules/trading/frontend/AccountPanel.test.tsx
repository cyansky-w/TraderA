import { expect, it } from "vitest";
import { leave } from "./AccountPanel";
import type { Desk } from "./api";
it("confirms only the last active panel with exposure",()=>{
 const a={panels:1,books:[{netQty:-2,orders:[{remainingQty:1}]}]} as Desk;
 expect(leave(a,"close").message).toContain("持仓 2 手");
 expect(leave({...a,panels:2},"close").decision).toBe("allow");
 expect(leave(a,"workspace").decision).toBe("allow");
});
