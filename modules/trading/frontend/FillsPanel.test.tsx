import { expect, it } from "vitest";
import { FillsPanel } from "./FillsPanel";
import { renderToStaticMarkup } from "react-dom/server";
import type { Props } from "./api";
it("separates personal fills from market prints",()=>{
 const html=renderToStaticMarkup(<FillsPanel {...{view:{books:[],fills:[]}} as unknown as Props}/>);
 expect(html).toContain("市场逐笔");
 expect(html).toContain("个人成交");
});

it("uses trade prices, coin units and USDT precision in the shared fills window",()=>{
 const view={currency:"USDT",books:[{positionId:"btc",terms:{contractId:"BTCUSDT",continuousSymbol:"BTC"},
   lastPrice:"50123.40",mark:"50000",lastTrade:{size:"0.001",side:"buy"}}],fills:[
   {fillId:"f:1",orderId:"o",contractId:"BTCUSDT",fee:"0.012345",price:"50123.40",qty:"0.001",source:"liquidation"}]};
 const html=renderToStaticMarkup(<FillsPanel {...{view} as unknown as Props}/>);
 for(const label of ["Binance","0.001 BTC","0.012345 USDT","模拟强平"])expect(html).toContain(label);
 expect(html).not.toContain("50000.00");
 expect(html).not.toContain("手数");
});
