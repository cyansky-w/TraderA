import { createRoot } from "react-dom/client";
import { ModuleContextProvider, TxRoot, type ModuleContext } from "@talyx/sdk";
import { client,type Desk,type Props } from "./api";
import { AccountPanel,leave } from "./AccountPanel";
import { OrderPanel } from "./OrderPanel";
import { FillsPanel } from "./FillsPanel";
import { PerpetualOrder, Wallet } from "./Perpetual";
import { styles } from "./styles";

export async function activate(ctx:ModuleContext) {
  for(const [name,Panel] of Object.entries({main:OrderPanel,account:AccountPanel,fills:FillsPanel,perpetual:PerpetualOrder,wallet:Wallet})) {
    ctx.panels.provide(name,(element,panel)=>{
      element.style.height="100%";
      const root=createRoot(element);
      let view:Desk|undefined, closed=false, busy=false, flash="", error=false;
      let timer:ReturnType<typeof setTimeout>;
      const run:Props["run"]=async(fn,message)=>{
        if(closed||busy||!view) return;
        busy=true; flash=""; render();
        try { await fn(); flash=message||""; error=false; }
        catch(e){ flash=e instanceof Error?e.message:String(e); error=true; }
        finally {
          busy=false; render();
          clearTimeout(timer);
          timer=setTimeout(()=>{flash="";render();},error?7000:2200);
        }
      };
      function render(){
        if(closed) return;
        root.render(<ModuleContextProvider.Provider value={panel}><TxRoot overlay={panel.overlayRoot} style={{height:"100%",minHeight:0}}>
          <style>{styles}</style><div className="sim">
            {flash&&<div role="status" className={"flash "+(error?"down":"up")}>{flash}</div>}
            {view?<Panel ctx={panel} view={view} busy={busy} run={run}/>:<div className="empty">正在同步模拟账户…</div>}
          </div></TxRoot></ModuleContextProvider.Provider>);
      }
      let retry:ReturnType<typeof setTimeout>;
      const lost=(message:string,reconnect=true)=>{
        if(closed) return;
        view=undefined;error=true;flash=message;render();
        clearTimeout(retry);
        if(reconnect) retry=setTimeout(start,1800);
      };
      function start(){void connect().catch(e=>lost(e.message||String(e)));}
      const connect=async()=>{
        const open=client(panel)["session.open"];
        const account=name==="perpetual"||name==="wallet" ? await open({mode:"live_sim",market:"usdm"}) : await open({mode:"demo"}).catch(e=>{
          if(!String(e?.message||e).includes("演示账户不可用")) throw e;
          return open({mode:"live_sim"});
        });
        if(closed) return;
        const {panelId,mountId}=panel.panelRef!;
        await panel.streams.subscribe("trading.events",{sessionId:String(account.sessionId),panelId,mountId,mode:"active"},item=>{
          if(!view) flash="";
          view=item as unknown as Desk;
          render();
        },{onEnd:e=>lost(e?.message||"账户已断开"),onReopen:()=>lost("正在重新同步",false)});
      };
      render();
      start();
      return {prepareLeave:reason=>leave(view,reason),dispose(){ closed=true; clearTimeout(retry); clearTimeout(timer); root.unmount(); }};
    });
  }
}
