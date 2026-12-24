import { useState } from "react";
import { canSubmit,captureLag,confirmed,client,identity,labels,money,price,show,time,tone,type Props } from "./api";
import { DemoControls } from "./DemoControls";

export function OrderPanel(p:Props) {
  const {ctx,view:a,run,busy}=p;
  const [side,setSide]=useState<"buy"|"sell">("buy"), [kind,setKind]=useState<"market"|"limit">("market");
  const [qty,setQty]=useState("1"), [limit,setLimit]=useState("21000");
  const b=a.books.find(x=>x.positionId===a.target), s=a.selection, last=a.fills.at(-1);
  const ready=canSubmit({selected:s?.revision??null,termsRevision:a.termsRevision,active:b?.status==="active"&&!a.paused,pending:busy,reason:a.reason});
  const symbol=b?.terms.contractId || s?.symbol || "未选中图表", action=side==="buy"?"买入":"卖出";
  const why=a.reason || (a.paused?"暂停等待新行情":!b?"请选择支持的期货图表":b.status!=="active"?labels[b.status]:
    !/^[1-9]\d{0,5}$/.test(qty)?"请输入正整数手数":kind==="limit"&&(!(Number(limit)>0)||Number(limit)%Number(b.terms.tickSize)!==0)?"限价须符合最小跳动":"");
  const send=async()=>{
    if(!b||!s||!ready||why) return;
    const target=ctx.platform.panels.list("chart.main").find(t=>t.panelId===s.panelId&&t.mountId===s.mountId);
    if(!target) throw new Error("图表已关闭，请重新选择");
    const local=await ctx.actions.call("chart.selection_state",{},{target}) as {pending:boolean;snapshot:{revision:number}};
    if(local.pending||local.snapshot?.revision!==s.revision) throw new Error("图表已切换，请核对合约后重试");
    const request={...identity(a,b),chartId:s.chartId,panelId:s.panelId,mountId:s.mountId,
      selectionRevision:s.revision,instrumentId:s.instrumentId,kind,side,qty,limitPrice:kind==="limit"?limit:null};
    await confirmed(()=>client(ctx)["orders.submit"](request));
  };
  return <>
    <section className="stack">
      <div className="row spread"><h3>{a.demo?"演示账户":"本地模拟"} <span className="tag">{a.demo?"F · 离线":"Tick-Stream"}</span></h3>
        <span className={ready?"up":"warn"}>● {a.reason|| (a.paused?"暂停等待新行情":b?labels[b.status]:"未连接")}</span></div>
      {!a.demo&&<div className="row spread">
        <small>{b ? b.terms.continuousSymbol+" · "+(a.tradingDay||"等待首笔") : "CME 股指期货"}
          {b?.status==="active"&&a.latencyMs!=null&&<span title="本机接收时间减去供应商采集时间，受两端时钟误差影响"> · {captureLag(a.latencyMs)}</span>}</small>
        {a.reason&&<button disabled={busy} onClick={()=>void run(async()=>{
          const res=await ctx.routes.fetch("/selection/refresh",{method:"POST"});
          if(!res.ok) throw new Error("刷新失败，请核对图表和数据源");
        },"")}>立即刷新</button>}
        <button onClick={()=>void run(async()=>{await ctx.platform.panels.openTarget({
          module:"market",panelType:"main",objectId:"source:tickstream"});},"")}>配置数据源</button>
      </div>}
      <div className="pair">
        <div><small>账户权益</small><div className="num">{money(a.equity)}</div></div>
        <div><small>当日盈亏</small><div className={"num "+tone(a.dailyPnl)}>{money(a.dailyPnl,true)}</div></div>
      </div>
      <div className="row spread muted"><span>余额 {money(a.balance)}</span><span>手续费 {money(a.fees)}</span><span>{busy?"同步中":"已保存"}</span></div>
    </section>
    <section className="stack">
      <div className="row spread"><h3>{symbol}</h3><strong className="num price">{b&&Number(b.received)?price(b.mark):"—"}</strong></div>
      {b&&<div className="row spread muted"><span>最小跳动 {b.terms.tickSize} · 每跳 {money(+b.terms.tickSize * +b.terms.multiplier)}</span><span>{time(b.received)}</span></div>}
      <div className="pair"><button className={side==="buy"?"buy":""} onClick={()=>setSide("buy")}>买入 / 做多</button><button className={side==="sell"?"sell":""} onClick={()=>setSide("sell")}>卖出 / 做空</button></div>
      <div className="pair"><button className={kind==="market"?"chosen":""} onClick={()=>setKind("market")}>市价</button><button className={kind==="limit"?"chosen":""} onClick={()=>setKind("limit")}>限价</button></div>
      <div className="pair"><label>数量 · 手<input aria-label="手数" type="number" min="1" value={qty} onChange={e=>setQty(e.target.value)}/></label>
        {kind==="limit"?<label>限价<input aria-label="限价价格" type="number" step={b?.terms.tickSize} value={limit} onChange={e=>setLimit(e.target.value)}/></label>:<label>撮合规则<div>下一笔 · 滑点 1 跳</div></label>}</div>
      <button className={"confirm "+side} disabled={!ready||!!why} onClick={()=>run(send,"已提交 · 等待合格逐笔")}>{action} {qty} 手 {symbol}</button>
      {why&&<div className="notice warn">{why} · 暂停开仓</div>}
      <div className="row spread"><small>市场逐笔</small>{b?.lastTrade?<span>{price(b.mark)} × {b.lastTrade.size} 手</span>:"—"}</div>
      <div className="row spread"><small>个人成交</small>{last?<span>{last.contractId} {price(last.price)} × {last.qty}</span>:"—"}</div>
    </section>
    <DemoControls {...p}/>
    <section className="row"><button className="grow" onClick={()=>show(ctx,"trading.account")}>打开账户</button><button className="grow" onClick={()=>show(ctx,"trading.fills")}>打开成交窗口</button></section>
  </>;
}
