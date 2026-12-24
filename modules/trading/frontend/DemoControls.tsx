import { control, time, type Props } from "./api";

export const scenarios:Record<string,string> = {single_step_market:"市价开平仓",limit_partial_and_cancel:"限价部分成交",
  multi_order_allocation:"多单分量",degraded_states:"行情异常",contract_roll:"合约换月",duplicate_request:"重复请求",lifecycle:"关闭与恢复"};

export function DemoControls(p:Props) {
  const {view:a,run,busy} = p, d=a.demo;
  if (!d) return null;
  const reset = (v:string) => {
    if (window.confirm("开启新的演示账本？原账本将保留，所有演示面板同步切换。")) void run(()=>control(p,"reset",v));
  };
  return <section className="demo stack">
    <div className="row spread"><h3>演示控制</h3><span className="muted">{time(a.clock)} · {d.cursor} / {d.count}</span></div>
    <div className="row">
      <select aria-label="演示场景" className="grow" value={d.scenario} disabled={busy} onChange={e=>reset(e.target.value)}>
        {d.cases.map(v=><option key={v} value={v}>{scenarios[v]}</option>)}
      </select>
      <button onClick={()=>reset(d.scenario)} disabled={busy}>重置</button>
    </div>
    <div className="row">
      <button className="chosen grow" disabled={busy || d.cursor>=d.count} onClick={()=>run(()=>control(p,"next"))}>
        {d.cursor>=d.count?"场景已完成":d.next.wait?"已操作，继续":"推进一步 →"}</button>
      <button title="重新发送最后一次订单请求，复用原请求号" onClick={()=>run(()=>control(p,"retry"),"已核对原请求")} disabled={busy}>重试请求</button>
    </div>
    {d.next.wait && <div className="warn">请先操作 · {d.next.wait}</div>}
    <small>图表为历史样例，成交按演示逐笔推进</small>
  </section>;
}
