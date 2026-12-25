import {useState} from "react";
import {createClient as marketClient} from "../../market/public/ts/types";
import {canSubmit, client, confirmed, identity, labels, price, time, tone, type Props, type Book} from "./api";

const number = (v:unknown, decimals=2) => (Number(v)||0).toLocaleString("en-US",{
  minimumFractionDigits:decimals,maximumFractionDigits:decimals,
});
const pct=(rate:string|null|undefined)=>rate==null?"—":(Number(rate)*100).toFixed(4)+"%";
const coin=(book:Book)=>book.terms.continuousSymbol;
const stamp=(ns:string)=>new Date(Number(ns)/1e6).toISOString().slice(5,19).replace("T"," ")+" UTC";

export function PerpetualOrder(props:Props){
  const a=props.view;
  const book=a.books.find(b=>b.positionId===a.target);
  const select=(base:string)=>props.run(async()=>{
    const match=await marketClient(props.ctx)["instruments.get"]({symbols:["binance:"+base+"/USDT:USDT"]});
    const id=match.items[0]?.instrument?.instrumentId;
    if(!id)throw Error("无法加载 Binance 永续合约，请检查行情源");
    await props.ctx.platform.panels.openTarget({module:"chart",panelType:"main",objectId:"instrument:"+id});
  });
  return <div className="usdm">
    <section className="stack">
      <div className="row spread"><h3>永续模拟 <span className="tag">Binance · USDT</span></h3>
        <span className={book?.status==="active"&&!a.reason&&!a.paused?"up":"warn"}>
          ● {a.reason||(a.paused?"等待新成交":book?labels[book.status]:"等候选图")}</span>
      </div>
      <div className="pair">
        <div><small>账户权益 · USDT</small><div className="num">{number(a.equity)}</div></div>
        <div><small>可用保证金</small><div className="num">{number(a.available)}</div></div>
      </div>
      <div className="row spread"><small>已用 {number(a.usedMargin)}</small><small>冻结 {number(a.frozenMargin)}</small>
        <small>今日 <span className={tone(a.dailyPnl)}>{number(a.dailyPnl)}</span></small></div>
    </section>
    <nav aria-label="永续品种">{["BTC","ETH"].map(base=>
      <button key={base} className={book&&coin(book)===base?"on":""} disabled={props.busy||!!book&&coin(book)===base}
        onClick={()=>void select(base)}>{base}USDT.P</button>)}</nav>
    {book?<Ticket {...props} key={book.positionId} book={book}/>:<div className="empty">
      在图表选择 Binance 的 BTCUSDT.P 或 ETHUSDT.P 永续合约
    </div>}
    <section className="row spread">
      <button onClick={()=>void runWallet(props)}>账户与持仓</button><small>本地撮合 · 不发送真实委托</small>
    </section>
  </div>;
}

async function runWallet({ctx,run}:Props){
  await run(async()=>{
    const panels=ctx.platform.panels, current=panels.list("trading.wallet")[0];
    if(current) panels.activate(current);
    else await panels.open({type:"trading.wallet"});
  });
}

function Ticket({ctx,view:a,book:b,run,busy}:Props & {book:Book}){
  const [kind,setKind]=useState<"market"|"limit">("market");
  const [qty,setQty]=useState(coin(b)==="BTC"?"0.002":"0.02");
  const [limit,setLimit]=useState("");
  const [chosen,setChosen]=useState(5);
  const locked=!!Number(b.netQty)||b.orders.some(o=>Number(o.remainingQty)>0);
  const leverage=locked?b.leverage??5:chosen;
  const s=a.selection, step=Number(b.terms.tickSize);
  const nominal=Number(qty)*Number(kind==="limit"?limit:b.mark);
  const required=nominal/leverage, min=coin(b)==="BTC"?50:20;
  const fresh=canSubmit({selected:s?.revision??null,termsRevision:a.termsRevision,active:b.status==="active"&&!a.paused,pending:busy,reason:a.reason});
  const issue=!/^\d{1,3}(\.\d{1,3})?$/.test(qty)||Number(qty)<=0?"数量须为 0.001 的正整数倍":
    kind==="limit"&&(!(Number(limit)>0)||Math.abs(Number(limit)/step-Math.round(Number(limit)/step))>1e-7)?"限价步长为 "+b.terms.tickSize:
    nominal<min?"最低委托 "+min+" USDT":required+nominal*0.0005>Number(a.available)?"可用保证金不足":"";
  const send=async(side:"buy"|"sell")=>{
    if(!fresh||issue||!s)return;
    const target=ctx.platform.panels.list("chart.main").find(t=>t.panelId===s.panelId&&t.mountId===s.mountId);
    if(!target)throw Error("请重新选择图表");
    const local=await ctx.actions.call("chart.selection_state",{},{target}) as {pending:boolean;snapshot:{revision:number}};
    if(local.pending||local.snapshot?.revision!==s.revision)throw Error("图表选择已变化");
    const request={...identity(a,b),chartId:s.chartId,panelId:s.panelId,mountId:s.mountId,
      selectionRevision:s.revision,instrumentId:s.instrumentId,kind,side,qty,leverage,limitPrice:kind==="limit"?limit:null};
    await confirmed(()=>client(ctx)["orders.submit"](request));
  };
  return <section className="stack">
    <div className="row spread"><h3>{b.terms.contractId} <small>永续</small></h3>
      <strong className="num price">{Number(b.lastPrice)?number(b.lastPrice):"—"}</strong></div>
    <div className="quote">
      <small>标记价格</small><span>{Number(b.mark)?number(b.mark):"—"}</span>
      <small>资金费率</small><span>{pct(b.fundingRate)}</span>
      <small>下次结算</small><span>{b.nextFundingTime?stamp(b.nextFundingTime):"—"}</span>
    </div>
    <div className="pair">
      <button className={kind==="market"?"chosen":""} onClick={()=>setKind("market")}>市价</button>
      <button className={kind==="limit"?"chosen":""} onClick={()=>{setKind("limit");if(!limit&&Number(b.lastPrice))setLimit(price(b.lastPrice!));}}>限价</button>
    </div>
    <div className="pair">
      <label>数量 · {coin(b)}<input aria-label="币数" type="number" step="0.001" min="0.001" value={qty} onChange={e=>setQty(e.target.value)}/></label>
      <label>全仓杠杆<select aria-label="杠杆" disabled={locked} value={leverage} onChange={e=>setChosen(Number(e.target.value))}>
        {Array.from({length:20},(_,i)=><option value={i+1} key={i}>{i+1}×</option>)}</select></label>
    </div>
    {kind==="limit"&&<label>限价 · USDT<input aria-label="委托价格" type="number" min={step} step={step} value={limit} onChange={e=>setLimit(e.target.value)}/></label>}
    <div className="ticket quote">
      <small>委托价值</small><span>{number(nominal)} USDT</span>
      <small>预计初始保证金</small><span>{number(required)} USDT</span>
      <small>预计手续费</small><span>{number(nominal*(kind==="limit"?0.0002:0.0005),4)} USDT</span>
    </div>
    {!!issue&&<small className="warn">{issue}</small>}
    <div className="actions">{(["buy","sell"] as const).map(side=>
      <button key={side} disabled={!fresh||!!issue} className={"confirm "+side}
        onClick={()=>void run(()=>send(side),"模拟委托已提交")}>{side==="buy"?"买入 / 做多":"卖出 / 做空"}</button>)}</div>
    <small>单向持仓 · 反向委托先平仓，超出部分反向开仓</small>
    <details><summary>模拟规则与风险</summary>
      每笔最小数量 0.001。持仓或挂单期间锁定杠杆。市价按下一笔聚合成交加一跳滑点，费率 0.05%。
      限价按对手方成交穿价撮合，费率 0.02%。按结算前最近一次标记价格和费率估算资金费。
      维持保证金按 0.5% 模拟，触发后按标记价强平。关闭全部永续面板会暂停模拟。
    </details>
  </section>;
}

export function walletOrders(books:Book[]){
  return books.flatMap(b=>b.orders.map(o=>({b,o}))).sort((x,y)=>
    Number(Number(y.o.remainingQty)>0)-Number(Number(x.o.remainingQty)>0) ||
    Number(BigInt(y.o.received)-BigInt(x.o.received)));
}

export function Wallet({ctx,view:a,run,busy}:Props){
  const [tab,setTab]=useState(0);
  const api=client(ctx), books=a.books.filter(b=>Number(b.netQty)!==0);
  const orders=walletOrders(a.books);
  const funding=(a.payments??[]).slice().reverse();
  const close=(b:Book)=>{
    const req={...identity(a,b),side:b.netQty>0?"sell" as const:"buy" as const,kind:"market" as const,
      qty:Math.abs(b.netQty).toFixed(3),reduceOnly:true,expectedVersion:b.version,positionId:b.positionId};
    void run(()=>confirmed(()=>api["orders.submit"](req)),"已提交只减仓委托");
  };
  return <div className="usdm">
    <nav>{["持仓 "+books.length,"委托 "+orders.filter(({o})=>Number(o.remainingQty)).length,"成交 "+a.fills.length,
      "资金费 "+funding.length,"账户"].map((x,i)=><button key={i} className={tab===i?"on":""} onClick={()=>setTab(i)}>{x}</button>)}
      <span className="grow"/><small>模拟 · USDT 全仓 · {a.upstream} 路行情</small></nav>
    {tab===0&&(books.length?<table><thead><tr>{["永续合约","方向","币数","杠杆","开仓均价","标记价格","保证金","浮动盈亏","行情","操作"].map(x=><th key={x}>{x}</th>)}</tr></thead>
      <tbody>{books.map(b=><tr key={b.positionId}><td>{b.terms.contractId}</td>
        <td className={tone(b.netQty)}>{b.netQty>0?"多":"空"}</td><td>{Math.abs(b.netQty)} {coin(b)}</td>
        <td>{b.leverage}×</td><td>{number(b.average)}</td><td>{number(b.mark)}</td>
        <td>{number(Math.abs(b.netQty)*Number(b.mark)/(b.leverage??5))}</td>
        <td className={tone(b.unrealizedPnl)}>{number(b.unrealizedPnl,4)}</td><td>{labels[b.status]}</td>
        <td><button disabled={busy||b.orders.some(o=>o.reduceOnly&&Number(o.remainingQty))} onClick={()=>close(b)}>市价平仓</button></td></tr>)}</tbody></table>
      :<div className="empty">当前空仓</div>)}
    {tab===1&&(orders.length?<table><thead><tr>{["合约","方向","价格","委托数量","已成","剩余","状态","操作"].map(x=><th key={x}>{x}</th>)}</tr></thead>
      <tbody>{orders.map(({b,o})=>{
        const cmd=()=>({...identity(a,b),orderId:o.orderId,expectedVersion:o.version});
        return <tr key={o.orderId}><td>{b.terms.contractId}</td><td>{o.side==="buy"?"买":"卖"}{o.reduceOnly?"平":""}</td>
          <td>{price(o.limitPrice)}</td><td>{o.qty}</td><td>{o.filledQty}</td><td>{o.remainingQty}</td><td>{labels[o.status]}</td>
          <td>{Number(o.remainingQty)>0&&<>
            {o.kind==="limit"&&<button disabled={busy} onClick={()=>{
              const remainingQty=window.prompt("新剩余币数",String(o.remainingQty));if(!remainingQty)return;
              const limitPrice=window.prompt("新限价",o.limitPrice??"");if(!limitPrice)return;
              void run(()=>api["orders.amend"]({...cmd(),remainingQty,limitPrice}),"委托已修改");
            }}>改单</button>}
            <button disabled={busy} onClick={()=>void run(()=>api["orders.cancel"](cmd()),"委托已撤销")}>撤单</button>
          </>}</td></tr>;
      })}</tbody></table>:<div className="empty">暂无委托</div>)}
    {tab===2&&(a.fills.length?<table><thead><tr>{["时间","合约","方向","币数","成交价","手续费","已实现毛利","来源"].map(x=><th key={x}>{x}</th>)}</tr></thead>
      <tbody>{a.fills.slice().reverse().map(x=><tr key={x.fillId}><td>{time(x.time)}</td><td>{x.contractId}</td><td>{x.side==="buy"?"买":"卖"}</td>
        <td>{x.qty}</td><td>{number(x.price)}</td><td>{number(x.fee,6)}</td><td className={tone(x.realizedPnl)}>{number(x.realizedPnl,4)}</td>
        <td>{x.source==="liquidation"?"模拟强平":"模拟撮合"}</td></tr>)}</tbody></table>:<div className="empty">暂无成交</div>)}
    {tab===3&&(funding.length?<table><thead><tr>{["结算时间","合约","费率","净持仓","标记价","资金费收支"].map(x=><th key={x}>{x}</th>)}</tr></thead>
      <tbody>{funding.map(x=><tr key={x.contractId+x.time}><td>{stamp(x.time)}</td><td>{x.contractId}</td><td>{pct(x.rate)}</td>
        <td>{x.qty}</td><td>{number(x.mark)}</td><td className={tone(x.amount)}>{number(x.amount,6)}</td></tr>)}</tbody></table>:
      <div className="empty">暂无资金费记录 · 结算时持仓才产生资金费</div>)}
    {tab===4&&<section className="metrics">{[
      ["权益",a.equity],["钱包余额",a.balance],["可用",a.available],["已用保证金",a.usedMargin],
      ["挂单冻结",a.frozenMargin],["维持保证金",a.maintenance],["浮动盈亏",a.unrealizedPnl],
      ["已实现毛利",a.realizedPnl],["手续费",a.fees],["资金费收支",a.funding],
    ].map(([k,v])=><div key={k}><small>{k} · USDT</small><b>{number(v,4)}</b></div>)}</section>}
  </div>;
}
