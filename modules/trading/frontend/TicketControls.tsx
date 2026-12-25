import {createClient as marketClient} from "../../market/public/ts/types";
import type {Book,Props} from "./api";

const shortcuts=[
  ["MNQ","xcme:MNQ"],["MES","xcme:MES"],
  ["BTCUSDT.P","binance:BTC/USDT:USDT"],["ETHUSDT.P","binance:ETH/USDT:USDT"],
] as const;

export function QuickSymbols(props:Omit<Props,"view">&{book?:Book}){
  const select=(symbol:string)=>props.run(async()=>{
    const match=await marketClient(props.ctx)["instruments.get"]({symbols:[symbol]});
    const id=match.items[0]?.instrument?.instrumentId;
    if(!id)throw Error("无法加载合约，请检查对应行情源");
    await props.ctx.platform.panels.openTarget({module:"chart",panelType:"main",objectId:"instrument:"+id});
  });
  return <nav className="shortcuts" aria-label="常用品种">{shortcuts.map(([label,symbol])=>{
    const current=props.book?.terms.continuousSymbol;
    const active=current && (current===label || current+"USDT.P"===label);
    return <button key={symbol} className={active?"on":""} disabled={props.busy||!!active}
      onClick={()=>void select(symbol)}>{label}</button>;
  })}</nav>;
}

export function Direction({side,choose}:{side:"buy"|"sell";choose:(side:"buy"|"sell")=>void}){
  return <div className="pair">{(["buy","sell"] as const).map(value=>
    <button key={value} aria-pressed={side===value} className={side===value?value:""}
      onClick={()=>choose(value)}>{value==="buy"?"买入 / 做多":"卖出 / 做空"}</button>)}</div>;
}
