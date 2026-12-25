import {expect, it} from "vitest";
import {renderToStaticMarkup} from "react-dom/server";
import {PerpetualOrder, Wallet, walletOrders} from "./Perpetual";
import type {Props} from "./api";

const props = {busy:false,view:{
  balance:"50000",available:"50000",equity:"50000",fees:"0",funding:"0",target:"btc",fills:[],
  selection:{revision:1},termsRevision:1,books:[{positionId:"btc",terms:{contractId:"BTCUSDT",continuousSymbol:"BTC",tickSize:"0.1"},
    netQty:"0.000",mark:"50000",lastPrice:"50000",fundingRate:"0.0001",orders:[],leverage:5,status:"active"}],
}} as unknown as Props;

it("offers coin quantities, USDT margin and both directions with fresh data",()=>{
  const text=renderToStaticMarkup(<PerpetualOrder {...props}/>);
  for(const label of ["BTCUSDT","做多","做空","USDT","0.001","0.0100%"]) expect(text).toContain(label);
  expect(text).not.toContain("CME");
});
it("treats a decimal zero balance in coins as flat",()=>{
  const text=renderToStaticMarkup(<Wallet {...props}/>);
  expect(text).toContain("当前空仓");
});

it("provides direct Binance perpetual switching inside the order panel",()=>{
  const text=renderToStaticMarkup(<PerpetualOrder {...props}/>);
  expect(text).toContain("ETHUSDT.P");
  expect(text).toContain("BTCUSDT.P");
});

it("keeps open orders visible ahead of another contract's old orders",()=>{
  const order=(remainingQty:string,received:string)=>({remainingQty,received});
  const books=[{orders:[order("0.001","1")]},{orders:[order("0.000","2")]}] as unknown as Props["view"]["books"];
  expect(walletOrders(books)[0].o.remainingQty).toBe("0.001");
});

it("chooses direction before a separate, instrument-specific confirmation on both markets",()=>{
 const html=renderToStaticMarkup(<PerpetualOrder {...props}/>);
 expect(html).toContain("买入 0.002 BTC");
 expect(html).toContain("MNQ");
});