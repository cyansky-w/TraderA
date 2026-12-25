import {useState} from "react";
import {type Desk,type Props,type Market,show} from "./api";
import {AccountPanel,leave} from "./AccountPanel";
import {OrderPanel} from "./OrderPanel";
import {FillsPanel} from "./FillsPanel";
import {PerpetualOrder,Wallet} from "./Perpetual";
import {QuickSymbols} from "./TicketControls";

export type Accounts=Partial<Record<Market,Desk>>;
const markets=["cme","usdm"] as const;
const title={cme:"CME · USD",usdm:"永续 · USDT"};

export function routeSelection(accounts:Accounts):{market?:Market;message?:string;symbol?:string}{
  // Never fall back to the previous account while the other stream catches up.
  const latest=Object.values(accounts).sort((a,b)=>(b.selection?.revision??-1)-(a.selection?.revision??-1))[0];
  const s=latest?.selection, market=latest?.selectionMarket;
  if(!s?.instrumentId)return {message:latest?.reason||"请在当前工作区选择图表品种"};
  if(market===undefined){
    // A running Host may predate selectionMarket. Require the exact chart revision and book.
    for(const key of markets){
      const a=accounts[key];
      if(a?.selection?.revision===s.revision && a.selection.instrumentId===s.instrumentId &&
         a.termsRevision===s.revision && a.target && a.books.some(b=>b.positionId===a.target))return {market:key};
    }
  }
  if(market==="unsupported")return {symbol:s.symbol,message:"当前模拟账户暂不支持该品种"};
  const matching=market&&accounts[market];
  if(!matching || matching.selectionMarket!==market || matching.selection?.revision!==s.revision ||
     matching.selection.instrumentId!==s.instrumentId){
    return {symbol:s.symbol,message:!market&&latest.reason||"正在同步交易品种…"};
  }
  return {market};
}

export function leaveDesk(accounts:Accounts,reason:string){
  const messages=markets.map(m=>leave(accounts[m],reason)).filter(x=>x.decision==="confirm").map(x=>x.message);
  return messages.length?{decision:"confirm" as const,message:[...new Set(messages)].join("\n")}:
    {decision:"allow" as const,message:""};
}

function exposure(view?:Desk){
  if(!view)return "";
  const positions=view.books.filter(b=>Number(b.netQty)!==0).length;
  const pending=view.books.reduce((n,b)=>n+b.orders.filter(o=>Number(o.remainingQty)>0).length,0);
  return positions||pending?`持仓 ${positions} · 挂单 ${pending}`:"";
}

type DeskProps=Omit<Props,"view">&{name:string;accounts:Accounts};
export function TradingDesk({name,accounts,...actions}:DeskProps){
  const route=routeSelection(accounts);
  const [pinned,pin]=useState<Market>();
  const order=name==="main"||name==="perpetual";
  const active=order?route.market:pinned??route.market;
  const view=active&&accounts[active];
  const other=active==="cme"?"usdm":"cme";
  const base={...actions,view:view!};
  return <>
    {!order&&<nav aria-label="查看模拟账户">
      <button className={!pinned?"on":""} onClick={()=>pin(undefined)}>跟随图表</button>
      {markets.map(m=><button key={m} className={pinned===m?"on":""} onClick={()=>pin(m)}>
        {title[m]} {exposure(accounts[m])}</button>)}
      <small>{view?("正在查看 "+title[active!]):"请选择账户"}</small>
    </nav>}
    {order&&active&&exposure(accounts[other])&&<div className="notice warn">
      {title[other]} · {exposure(accounts[other])}，仍在模拟</div>}
    {!view?<section className="stack">
      <h3>{route.symbol||"交易下单"}</h3>
      <div className="notice warn">{route.message||"正在同步模拟账户…"}</div>
      {order&&<>
        <small>支持 CME 股指期货和 Binance BTC、ETH 的 USDT 本位永续。可直接在图表切换品种。</small>
        <QuickSymbols {...actions}/>
      </>}
    </section>:order?
      (active==="usdm"?<PerpetualOrder {...base}/>:<OrderPanel {...base} key={view.target||view.selection?.instrumentId}/>):
      name==="fills"?<FillsPanel {...base}/>:active==="usdm"?<Wallet {...base}/>:<AccountPanel {...base}/>}
    {order&&<section className="row">
      <button className="grow" onClick={()=>show(actions.ctx,"trading.account")}>打开账户</button>
      <button className="grow" onClick={()=>show(actions.ctx,"trading.fills")}>打开成交窗口</button>
    </section>}
  </>;
}
