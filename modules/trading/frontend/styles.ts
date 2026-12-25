export const styles = `
.sim {height:100%; overflow:auto; background:var(--tx-panel);color:var(--tx-text);font-size:13px;font-variant-numeric:tabular-nums;line-height:1.55;box-sizing:border-box;--pos:#24b497;--neg:#ec6274}
.sim * {box-sizing:border-box}
.sim section{padding:12px 14px;border-bottom:1px solid var(--tx-line-2)}
.sim h3,.sim p{margin:0}.sim h3{font-size:14px;font-weight:600}.sim small,.sim .muted,.sim label{font-size:12px;color:var(--tx-text-2)}
.sim .row,.sim nav{display:flex;align-items:center;gap:7px;flex-wrap:wrap}
.sim .spread{justify-content:space-between}
.sim .grow{flex:1}
.sim .tag{font-size:11px;border:1px solid var(--tx-line-3);border-radius:4px;padding:1px 6px;background:var(--tx-raised);color:var(--tx-text-2)}
.sim .up{color:var(--pos)}.sim .down{color:var(--neg)}.sim .warn{color:var(--tx-ember-text)}
.sim .pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:7px}
.sim .num{font-size:18px;font-weight:600;letter-spacing:-.3px}.sim .price{font-size:23px}
.sim input,.sim button,.sim select {font:inherit;color:var(--tx-text);background:var(--tx-raised);border:1px solid var(--tx-line-2);border-radius:5px;padding:5px 9px;min-width:0;cursor:pointer}
.sim input{width:100%;margin-top:4px;cursor:text}.sim button:hover{border-color:var(--tx-line-3);filter:brightness(1.13)}
.sim button:disabled{opacity:.52;cursor:default}
.sim button.chosen{background:var(--tx-ember-select);color:var(--tx-ember-text);border-color:var(--tx-ember)}
.sim button.buy{background:var(--pos);color:#071e1c}.sim button.sell{background:var(--neg);color:#240910}
.sim button.confirm{width:100%;font-weight:650;font-size:14px;padding:9px}
.sim .stack{display:grid;gap:10px}.sim .notice{font-size:12px;padding:7px 10px;background:var(--tx-raised);border-radius:4px}
.sim .notice.error{border-left:3px solid var(--neg)}
.sim .demo{background:var(--tx-card)}.sim .demo select{max-width:100%}
.sim nav{padding:5px 12px;border-bottom:1px solid var(--tx-line);gap:10px}
.sim nav button{border:0;border-bottom:2px solid transparent;background:none;border-radius:0;color:var(--tx-text-2)}
.sim nav button.on{border-bottom-color:var(--tx-ember);color:var(--tx-text)}
.sim table{width:100%;border-collapse:collapse;white-space:nowrap;font-size:12px}
.sim td,.sim th{text-align:left;padding:7px 12px;border-bottom:1px solid var(--tx-line)}
.sim th{color:var(--tx-text-2);background:var(--tx-card);font-weight:500;position:sticky;top:0}
.sim td button{font-size:12px;padding:3px 8px;margin-right:5px}
.sim .empty{text-align:center;padding:24px;color:var(--tx-text-3)}
.sim .metrics{display:flex;gap:28px;flex-wrap:wrap}.sim .metrics b{display:block;font-size:16px}
.sim .flash{position:sticky;top:0;z-index:3;padding:6px 12px;background:var(--tx-raised);border-bottom:1px solid var(--tx-line-2);overflow-wrap:anywhere}
.sim .usdm select{width:100%;margin-top:4px}
.sim .usdm .quote{display:grid;grid-template-columns:1fr auto;align-items:baseline;gap:4px 8px}
.sim .usdm .quote span:nth-child(even){text-align:right}
.sim .usdm .quote small{align-self:center}
.sim .usdm .ticket{background:var(--tx-card);border-radius:5px;padding:8px 10px}
.sim .usdm .tag{font-weight:500;letter-spacing:0.2px}
.sim nav.shortcuts{gap:4px;padding:4px 10px}
.sim nav.shortcuts button{padding:6px;font-size:12px}
.sim nav.shortcuts button.on{opacity:1}
.sim .usdm .fit{min-width:0;overflow-wrap:anywhere}
.sim .usdm details{font-size:12px;color:var(--tx-text-2)}
.sim .usdm summary{cursor:pointer}
.sim .tape{border-left:2px solid var(--tx-line-3);padding-left:9px}
`;
