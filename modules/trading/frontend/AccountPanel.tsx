import { useState } from "react";
import { client,identity,labels,money,price,time,tone,type Props,type Desk,type Book,type Order } from "./api";
import { Personal } from "./FillsPanel";

export function leave(a:Desk|undefined, reason:string) {
  const allow={decision:"allow" as const,message:""};
  if(reason!=="close" || (a && a.panels>1)) return allow;
  if(!a) return {decision:"confirm" as const,message:"账户状态未确认，关闭最后面板将暂停撮合。"};
  const n=a.books.reduce((n,b)=>n+b.orders.filter(o=>Number(o.remainingQty)>0).length,0);
  if(a.currency==="USDT"){
    const positions=a.books.filter(b=>Number(b.netQty)!==0).length;
    return n||positions?{decision:"confirm" as const,message:`永续挂单 ${n} 笔 · 持仓 ${positions} 个品种。关闭后暂停模拟撮合与资金费更新。`}:allow;
  }
  const q=a.books.reduce((n,b)=>n+Math.abs(b.netQty),0);
  return n||q?{decision:"confirm" as const,message:`挂单 ${n} 笔 · 持仓 ${q} 手。关闭后暂停撮合并保留账本。`}:allow;
}

function Metrics({a}:{a:Desk}){
  return <section className="metrics">{[
    ["账户权益",a.equity],["余额",a.balance],["手续费",a.fees],["已实现毛利",a.realizedPnl],
    ["浮动盈亏",a.unrealizedPnl],["当日净盈亏",a.dailyPnl]
  ].map(([label,v],i)=><div key={label}><small>{label}</small><b className={i>2?tone(v):""}>{money(v,i>2)}</b></div>)}</section>;
}
export function AccountPanel({ctx,view:a,run,busy}:Props) {
  const [tab,setTab]=useState(0),[readonly,setReadonly]=useState<Desk>();
  const api=client(ctx), books=a.books.filter(b=>b.netQty);
  const orders=a.books.flatMap(b=>b.orders.map(o=>({b,o}))), pending=orders.filter(({o})=>o.remainingQty);
  const cmd=(b:Book,o:Order)=>({...identity(a,b),orderId:o.orderId,expectedVersion:o.version});
  const cancel=(b:Book,o:Order)=>api["orders.cancel"](cmd(b,o));
  const amend=(b:Book,o:Order)=>{
    const remainingQty=window.prompt("剩余手数",String(o.remainingQty));
    if(!remainingQty) return;
    const limitPrice=o.limitPrice&&b.status==="active"?window.prompt("新限价",o.limitPrice):o.limitPrice;
    if(o.limitPrice&&!limitPrice) return;
    void run(()=>api["orders.amend"]({...cmd(b,o),remainingQty,limitPrice}),"已修改委托");
  };
  const settle=(b:Book)=>{
    const settlePrice=window.prompt("人工结算价 · "+b.terms.contractId,b.mark);
    if(!settlePrice||!window.confirm("以 "+settlePrice+" 结算隔离仓位并计入手续费？")) return;
    void run(()=>api["account.settle_isolated"]({...identity(a,b),positionId:b.positionId,
      expectedVersion:b.version,qty:String(Math.abs(b.netQty)),settlePrice}),"隔离仓位已结算");
  };
  const close=(b:Book,reverse=false)=>{
    if(reverse&&!window.confirm("按下一笔市价平仓，再反向开立相同手数？")) return;
    void run(async()=>{
      const s=a.selection;
      if(reverse){
        const target=ctx.platform.panels.list("chart.main").find(t=>t.panelId===s?.panelId&&t.mountId===s.mountId);
        if(!s||!target||b.positionId!==a.target) throw Error("请选择对应图表");
        const local=await ctx.actions.call("chart.selection_state",{},{target}) as {pending:boolean;snapshot:{revision:number}};
        if(local.pending||local.snapshot?.revision!==s.revision) throw Error("选图已变化");
      }
      return api["orders.submit"]({...identity(a,b),side:b.netQty>0?"sell":"buy",kind:"market",
        qty:String(Math.abs(b.netQty)*(reverse?2:1)),reduceOnly:!reverse,expectedVersion:b.version,positionId:b.positionId,
        ...(reverse&&s?{chartId:s.chartId,panelId:s.panelId,mountId:s.mountId,selectionRevision:s.revision,instrumentId:s.instrumentId}:{})});
    },"已提交 · 等待有效逐笔");
  };
  return <>
    <nav>{["持仓 "+books.length,"挂单 "+pending.length,"成交 "+a.fills.length,"账户"].map((x,i)=>
      <button key={i} onClick={()=>setTab(i)} className={tab===i?"on":""}>{x}</button>)}
      <span className="grow"/><small>{a.demo?"演示":"本地模拟"} · {a.sessionId.slice(0,8)} · {a.windows} 工作区 · {a.panels} 面板 · {a.upstream} 行情订阅</small>
      <span className="tag">{a.paused?"暂停等待新行情":"已保存 · "+a.revision}</span>
      {tab===1&&<button disabled={busy||!pending.length} onClick={()=>{
        if(window.confirm("撤销全部 "+pending.length+" 笔挂单？")) void run(async()=>{const failures:string[]=[];
          for(const {b,o} of pending) {
            try {await cancel(b,o);} catch(e){failures.push(o.orderId.slice(0,8)+" "+String(e));}
          }
          if(failures.length) throw Error(failures.join(" / "));});
      }}>全部撤单</button>}
    </nav>
    {a.books.filter(b=>b.review).map(b=><details key={b.positionId} className="notice warn">
      <summary>{b.terms.contractId} · 换月核查 · {b.review!.fills.length} 笔成交</summary>
      <p>核查时段 {time(b.review!.start)} 至 {time(b.review!.end)} · 持仓 {b.review!.qty} 手 · 标价 {b.review!.mark}</p>
      <p>已实现 {money(b.review!.realized)} · 浮动 {money(b.review!.unrealized)}</p>
      <p>{b.review!.fills.join(" / ")}</p>
    </details>)}
    {tab===0&&(books.length?<table><thead><tr>{["具体合约","方向","手数","开仓均价","标记价","浮动盈亏","已实现","状态","操作"].map(x=><th key={x}>{x}</th>)}</tr></thead>
      <tbody>{books.map(b=>{
        const closing=b.orders.some(o=>o.reduceOnly&&o.remainingQty);
        return <tr key={b.positionId}><td>{b.terms.contractId}</td><td className={tone(b.netQty)}>{b.netQty>0?"多":"空"}</td><td>{Math.abs(b.netQty)}</td>
          <td>{price(b.average)}</td><td>{price(b.mark)}</td><td className={tone(b.unrealizedPnl)}>{money(b.unrealizedPnl,true)}</td>
          <td>{money(b.realizedPnl,true)}</td><td>{labels[b.status]}{closing&&" · 平仓待成交"}</td>
          <td>{b.status==="isolated"?<button disabled={busy} onClick={()=>settle(b)}>人工结算</button>:<>
            <button disabled={busy||closing} onClick={()=>close(b)}>{b.status==="active"?"平仓":"紧急平仓"}</button>
            <button disabled={busy||closing||a.paused||a.target!==b.positionId||b.status!=="active"} onClick={()=>close(b,true)}>反手</button>
          </>}</td></tr>;
      })}</tbody></table>:<div className="empty">当前空仓</div>)}
    {tab===1&&(orders.length?<table><thead><tr>{["订单号","合约","方向","委托价","手数","已成","剩余","状态","提交时间","操作"].map(x=><th key={x}>{x}</th>)}</tr></thead>
      <tbody>{orders.slice().reverse().map(({b,o})=><tr key={o.orderId}>
        <td title={o.orderId}>{o.orderId.slice(0,8)}</td><td>{b.terms.contractId}</td><td>{o.side==="buy"?"买":"卖"}{o.reduceOnly?"平":""}</td>
        <td>{price(o.limitPrice)}</td><td>{o.qty}</td><td>{o.filledQty}</td><td>{o.remainingQty}</td><td>{labels[o.status]}</td><td>{time(o.received)}</td>
        <td>{!!o.remainingQty&&<><button disabled={busy||o.kind==="market"} onClick={()=>amend(b,o)}>{b.status==="active"?"改单":"减量"}</button>
          <button disabled={busy} onClick={()=>run(()=>cancel(b,o),"已撤单")}>撤单</button></>}</td>
      </tr>)}</tbody></table>:<div className="empty">暂无委托</div>)}
    {tab===2&&<Personal view={a}/>}
    {tab===3&&<>{a.demo&&<nav><button className={!readonly?"on":""} onClick={()=>setReadonly(undefined)}>演示账户</button>
      <button className={readonly?"on":""} onClick={()=>run(async()=>{
        const live=await api["session.open"]({mode:"live_sim"});
        setReadonly(await api["account.summary"]({sessionId:String(live.sessionId)}) as unknown as Desk);
      })}>实时模拟 · 只读</button></nav>}<Metrics a={readonly||a}/></>}
  </>;
}
