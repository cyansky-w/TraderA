import { expect, it } from "vitest";
import { DemoControls } from "./DemoControls";
import { renderToStaticMarkup } from "react-dom/server";
import type { Props } from "./api";
it("hides controls in normal accounts",()=>{
 expect(renderToStaticMarkup(<DemoControls {...{view:{}} as Props}/>)).toBe("");
});
