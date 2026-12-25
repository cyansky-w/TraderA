import type { ModuleContext } from "@talyx/sdk";
import { createClient } from "../public/ts/types";

export function captureLag(ms?: number | null) {
  return ms == null ? "" : `采集至本机 ${ms} ms`;
}

export function canSubmit(x: { selected: number | null; termsRevision: number; active: boolean; pending: boolean; reason?:string }) {
  return x.selected !== null && x.selected === x.termsRevision && x.active && !x.pending && !x.reason;
}
export interface Order {
  side: "buy" | "sell"; orderId: string; version: number; kind: string; limitPrice: string | null;
  remainingQty: number; filledQty: number; qty: number; status: string; reduceOnly: boolean; received: string;
}
export interface Book {
  leverage?:number; lastPrice?:string; fundingRate?:string|null; nextFundingTime?:string;
  review?: {start:string;end:string;fills:string[];qty:number;mark:string;realized:string;unrealized:string};
  positionId: string; terms: {contractId: string; continuousSymbol: string; tickSize: string; multiplier: string; feePerSide: string};
  mark: string; average: string; netQty: number; status: string; unrealizedPnl: string; realizedPnl: string; received: string;
  lastTrade: { side: string; size: string } | null; sequence: number; orders: Order[]; version: number;
}
export interface Fill {
  fillId: string; orderId: string; time: string; price: string; qty: number; side: string;
  contractId: string; fee: string; realizedPnl: string; source: string;
}
export type Market = "cme" | "usdm";
export interface Desk {
  selectionMarket?:Market|"unsupported"|null;
  payments?:{time:string;rate:string;amount:string;qty:string;mark:string;contractId:string}[];
  currency?:string; usedMargin?:string; available?:string; frozenMargin?:string; maintenance?:string; funding?:string;
  latencyMs?: number | null;
  tradingDay?: string;
  sessionId: string; clock: string; revision: number; mode: string; books: Book[]; fills: Fill[];
  equity: string; balance: string; fees: string; realizedPnl: string; unrealizedPnl: string; dailyPnl: string;
  selection?: {panelId:string; mountId:string; chartId:string; revision:number; instrumentId:string; symbol:string};
  demo?: {scenario:string; cases:string[]; cursor:number; count:number; next:{wait?:string}};
  termsRevision: number; target: string; reason: string; paused: boolean; panels: number; windows: number; upstream: number;
}
export type Props = {
  ctx: ModuleContext; view: Desk; busy: boolean;
  run: (fn:()=>Promise<unknown>, message?:string)=>Promise<void>;
};
export const labels: Record<string,string> = {
  disconnected:"行情已断开",gap:"行情序号中断",overflow:"行情积压溢出",stale:"行情已陈旧",isolated:"换月隔离",
  active:"行情正常",connected:"等待新行情",waiting:"等待新行情",pending:"待成交",filled:"全部成交",partial:"部分成交",cancelled:"已撤单"
};
export const money = (x:string|number, sign=false) => Number(x).toLocaleString("en-US",{
  style:"currency",currency:"USD",signDisplay:sign?"exceptZero":"auto",minimumFractionDigits:2,
});
export const price = (x:string|number|null) => x==null ? "市价" : Number(x).toFixed(2);
export const time = (ns:string|number) => Number(ns) ? new Date(Number(ns)/1e6).toISOString().slice(11,19)+" UTC":"—";
export const tone = (x:string|number) => Number(x)>0?"up":Number(x)<0?"down":"";
export const identity = (a:Desk,b:Book) => ({sessionId:a.sessionId,contractInstrumentId:b.positionId,
  contractId:b.terms.contractId,requestId:crypto.randomUUID()});
export const client = createClient;
export async function confirmed<T>(submit:()=>Promise<T>) {
  try {return await submit();}
  catch(e) {
    if((e as {code?:string})?.code!=="timeout") throw e;
    return submit();
  }
}
export async function submitSelected(ctx:ModuleContext,a:Desk,b:Book,
  order:{kind:"market"|"limit";side:"buy"|"sell";qty:string;limitPrice:string|null;leverage?:number}) {
  const s=a.selection;
  const target=ctx.platform.panels.list("chart.main").find(t=>t.panelId===s?.panelId&&t.mountId===s.mountId);
  if(!s||!target||b.positionId!==a.target||a.termsRevision!==s.revision)throw Error("请重新选择图表");
  const local=await ctx.actions.call("chart.selection_state",{},{target}) as {pending:boolean;snapshot?:{revision:number}};
  if(local.pending||local.snapshot?.revision!==s.revision)throw Error("图表已切换，请核对合约后重试");
  const request={...identity(a,b),chartId:s.chartId,panelId:s.panelId,mountId:s.mountId,
    selectionRevision:s.revision,instrumentId:s.instrumentId,...order};
  return confirmed(()=>client(ctx)["orders.submit"](request));
}

export async function show(ctx:ModuleContext,type:string) {
  const p = ctx.platform.panels, current = p.list(type)[0] ?? (type==="trading.account" ? p.list("trading.wallet")[0] : undefined);
  if (current) p.activate(current); else await p.open({type});
}
export async function control({view,ctx}:Props,command:string,scenario=view.demo?.scenario) {
  const res = await ctx.routes.fetch("/demo/control",{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({sessionId:view.sessionId,scenario,command,stepId:view.sessionId+":"+view.demo?.cursor})});
  const data = await res.json();
  if (!res.ok) throw new Error(data.error);
  return data;
}
