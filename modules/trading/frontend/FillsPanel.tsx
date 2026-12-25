import { labels,money,price,time,tone,type Props,type Desk } from "./api";

export function Personal({view:a}:{view:Desk}) {
  const coins=a.currency==="USDT";
  const amount=(x:string,sign=false)=>coins?Number(x).toFixed(6)+" USDT":money(x,sign);
  if(!a.fills.length) return <div className="empty">暂无个人成交</div>;
  return <table><thead><tr>{["成交编号","订单号","合约","方向",coins?"币数":"手数","成交价","已实现","手续费","时间","来源"].map(x=><th key={x}>{x}</th>)}</tr></thead>
  <tbody>{a.fills.slice().reverse().map(f=><tr key={f.fillId}>
    <td title={f.fillId}>{f.fillId.split(":").slice(1).join("-")}</td><td title={f.orderId}>{f.orderId.slice(0,8)}</td>
    <td>{f.contractId}</td><td className={f.side==="buy"?"up":"down"}>{f.side==="buy"?"买":"卖"}</td>
    <td>{f.qty}</td><td>{price(f.price)}</td><td className={tone(f.realizedPnl)}>{amount(f.realizedPnl,true)}</td>
    <td>{amount(f.fee)}</td><td>{time(f.time)}</td><td>{f.source==="liquidation"?"模拟强平":f.source==="simulation"?"模拟撮合":"人工结算"}</td>
  </tr>)}</tbody></table>;
}

export function FillsPanel({view:a}:Props) {
  return <><section className="stack"><h3>市场逐笔 · {a.demo?"演示":a.currency==="USDT"?"Binance · 本地模拟":"Tick-Stream · 本地模拟"}</h3>
    {a.books.map(b=><div key={b.positionId} className="row tape">
      <b>{b.terms.contractId}</b><span>{labels[b.status]}</span>
      {b.lastTrade&&<><span className="num">{price(b.lastPrice||b.mark)}</span> × {b.lastTrade.size} {a.currency==="USDT"?b.terms.continuousSymbol:"手"}
      <span>{b.lastTrade.side==="buy"?"主动买":b.lastTrade.side==="sell"?"主动卖":"方向未知"}</span>
      <small>{time(b.received)} · #{b.sequence}</small></>}
    </div>)}</section>
    <section><h3>个人成交 · {a.fills.length} 笔</h3></section><Personal view={a}/></>;
}
