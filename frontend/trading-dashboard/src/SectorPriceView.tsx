import {ReportDialog} from "./WorkspaceUI";
import {EvidenceBars} from "./TerminalCharts";
type Window={stock_return_percent:number;peer_median_return_percent:number;difference_pp:number;peer_count:number;peers_below:number;peers_equal:number;peers_above:number;peer_percentile:number;first_date:string;last_date:string;calendar_status:string;source_code:string};
export type SectorPriceEvidence={exchange:string;isin:string;id:number;as_of:string;sector:string;industry:string|null;sector_windows:Record<string,Window>;industry_windows:Record<string,Window>;notice:string};
const fmt=(v:number)=>v.toLocaleString("en-IN",{maximumFractionDigits:2});
export default function SectorPriceView({report}:{report:SectorPriceEvidence}){
 return <ReportDialog title={<>Sector &amp; industry price comparison · {report.exchange}</>} retainContent>
 <p>{report.sector}{report.industry?" · "+report.industry:""} · through {report.as_of}</p>
 {(["20","60","120","252"]).filter(n=>report.sector_windows[n]||report.industry_windows[n]).map(n=>{const s=report.sector_windows[n],i=report.industry_windows[n];return <EvidenceBars key={n} title={n+" observations · relative peer performance"} unit=" pp" rows={[{label:"Stock vs sector median",value:s?.difference_pp},{label:"Stock vs industry median",value:i?.difference_pp}]}/>;})}
 <p className="muted tiny">Matched peer sample only; these differences are not sector index returns or a full-market heatmap.</p>
 {(["sector","industry"] as const).map(kind=>{const windows=kind==="sector"?report.sector_windows:report.industry_windows;return <div key={kind}><h4>{kind==="sector"?"Sector":"Industry"} peer sample</h4>{Object.keys(windows).length?<div className="tablewrap"><table><thead><tr><th>Observations</th><th>Stock</th><th>Peer median</th><th>Difference</th><th>Peer percentile</th><th>Peers</th></tr></thead><tbody>{["20","60","120","252"].filter(n=>windows[n]).map(n=>{const w=windows[n];return <tr key={n}><td>{n} returns <small>{w.first_date} – {w.last_date}</small></td><td>{fmt(w.stock_return_percent)}%</td><td>{fmt(w.peer_median_return_percent)}%</td><td>{w.difference_pp>0?"+":""}{fmt(w.difference_pp)} pp</td><td>{fmt(w.peer_percentile)}%</td><td>{w.peer_count}</td></tr>})}</tbody></table></div>:<p className="muted tiny">Insufficient matched {kind} peers.</p>}
 {Object.entries(windows).map(([n,w])=><p className="muted tiny" key={n}>{n}: {w.peers_below} below · {w.peers_equal} equal · {w.peers_above} above · {w.calendar_status==="MATCHED_STORED_NSE_INDEX_SESSIONS"?"Stored NSE index sessions matched":"Observed dates only"} · {w.source_code}.</p>)}</div>})}
 <p className="muted tiny">{report.notice}</p></ReportDialog>;
}
