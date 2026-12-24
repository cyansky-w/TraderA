import { expect, it } from "vitest";
import { FillsPanel } from "./FillsPanel";
import { renderToStaticMarkup } from "react-dom/server";
import type { Props } from "./api";
it("separates personal fills from market prints",()=>{
 const html=renderToStaticMarkup(<FillsPanel {...{view:{books:[],fills:[]}} as unknown as Props}/>);
 expect(html).toContain("市场逐笔");
 expect(html).toContain("个人成交");
});
