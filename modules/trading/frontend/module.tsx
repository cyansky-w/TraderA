import { createRoot } from "react-dom/client";
import { ModuleContextProvider, TxRoot, type ModuleContext } from "@talyx/sdk";
import { client,type Desk,type Props } from "./api";
import { TradingDesk,leaveDesk,type Accounts } from "./TradingDesk";
import { styles } from "./styles";

export async function activate(ctx:ModuleContext) {
  // Legacy IDs only restore existing layouts. Every new workspace uses main + account.
  for(const name of ["main","account","fills","perpetual","wallet"]) {
    ctx.panels.provide(name,(element,panel)=>{
      element.style.height="100%";
      const root=createRoot(element);
      const accounts:Accounts={};
      let closed=false, busy=false, flash="", error=false;
      let timer:ReturnType<typeof setTimeout>;
      const run:Props["run"]=async(fn,message)=>{
        if(closed||busy) return;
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
            <TradingDesk name={name} accounts={accounts} ctx={panel} busy={busy} run={run}/>
          </div></TxRoot></ModuleContextProvider.Provider>);
      }
      const cleanup:(()=>void)[]=[];
      for(const market of ["cme","usdm"] as const){
        let retry:ReturnType<typeof setTimeout>;
        let generation=0;
        const lost=(id:number,message:string,reconnect=true)=>{
          if(closed||id!==generation)return;
          delete accounts[market];
          error=true; flash=message; render();
          clearTimeout(retry);
          if(reconnect)retry=setTimeout(start,1800);
        };
        const start=()=>{
          const id=++generation;
          void connect(id).catch(e=>lost(id,e.message||String(e)));
        };
        const connect=async(id:number)=>{
          const open=client(panel)["session.open"];
          const account=market==="usdm"?await open({mode:"live_sim",market}):await open({mode:"demo"}).catch(e=>{
            if(!String(e?.message||e).includes("演示账户不可用"))throw e;
            return open({mode:"live_sim",market});
          });
          if(closed||id!==generation)return;
          const {panelId,mountId}=panel.panelRef!;
          await panel.streams.subscribe("trading.events",{sessionId:String(account.sessionId),panelId,mountId,mode:"active"},item=>{
            if(closed||id!==generation)return;
            if(!accounts[market])flash="";
            accounts[market]=item as unknown as Desk;
            render();
          },{onEnd:e=>lost(id,e?.message||"账户已断开"),onReopen:()=>lost(id,"正在重新同步",false)});
        };
        cleanup.push(()=>clearTimeout(retry));
        start();
      }
      render();
      return {prepareLeave:reason=>leaveDesk(accounts,reason),dispose(){
        closed=true; cleanup.forEach(fn=>fn()); clearTimeout(timer); root.unmount();
      }};
    });
  }
}
