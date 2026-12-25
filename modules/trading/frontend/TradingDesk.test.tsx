import {it,expect} from "vitest";
import {renderToStaticMarkup} from "react-dom/server";
import {TradingDesk,routeSelection,leaveDesk} from "./TradingDesk";
import type {Desk,Props} from "./api";

function snapshot(market:string, revision:number, currency:string):Desk{
  return {currency,selectionMarket:market,sessionId:currency,panels:1,books:[],fills:[],
    selection:{revision,symbol:"BTC",instrumentId:"id"+revision},termsRevision:revision} as unknown as Desk;
}
const cme=snapshot("cme",1,"USD"), btc=snapshot("usdm",2,"USDT");
it("never keeps an old order form while another account is catching up",()=>{
  expect(routeSelection({cme,usdm:btc}).market).toBe("usdm");
  expect(routeSelection({cme:snapshot("usdm",3,"USD"),usdm:btc}).market).toBeUndefined();
  expect(routeSelection({cme:snapshot("unsupported",3,"USD"),usdm:btc}).market).toBeUndefined();
  expect(routeSelection({cme:snapshot("cme",4,"USD"),usdm:btc}).market).toBe("cme");
});
it("routes the same panel and legacy layouts by the active chart only",()=>{
  const props={busy:false} as Props;
  const accounts={cme,usdm:btc};
  for(const name of ["main","perpetual"]){
    const html=renderToStaticMarkup(<TradingDesk {...props} name={name} accounts={accounts}/>);
    expect(html).toContain("USDT");
    expect(html).not.toContain("手数");
    const switched=renderToStaticMarkup(<TradingDesk {...props} name={name}
      accounts={{...accounts,cme:snapshot("cme",3,"USD")}}/>);
    expect(switched).toContain("手数");
    expect(switched).not.toContain("杠杆");
    const blocked=renderToStaticMarkup(<TradingDesk {...props} name={name}
      accounts={{...accounts,cme:snapshot("unsupported",3,"USD")}}/>);
    expect(blocked).toContain("暂不支持");
    expect(blocked).not.toContain("做多");
  }
});
it("includes exposure in the other ledger and ignores decimal zero quantities",()=>{
  const usdm={...btc,books:[{netQty:"0.000",orders:[{remainingQty:"0.000"}]}]} as unknown as Desk;
  expect(leaveDesk({cme,usdm},"close").decision).toBe("allow");
  usdm.books[0].netQty=0.1;
  expect(leaveDesk({cme,usdm},"close").decision).toBe("confirm");
});

it("can display an existing session on a pre-upgrade host only for a resolved target",()=>{
 const old={...btc,selectionMarket:undefined,target:"btc",books:[{positionId:"btc"}]} as Desk;
 expect(routeSelection({usdm:old}).market).toBe("usdm");
 expect(routeSelection({usdm:{...old,termsRevision:1}}).market).toBeUndefined();
});