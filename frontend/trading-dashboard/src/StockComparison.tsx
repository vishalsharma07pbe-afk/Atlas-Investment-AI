import {ReportDialog} from "./WorkspaceUI";
import {useEffect,useRef,useState} from "react";
type Item={id:number;isin:string|null;symbol:string;exchange:string;security_name:string|null;series:string|null;listing_status:string};
type Report={status:string;qualified:false;items:{id:number;symbol?:string;exchange?:string;status:string}[];pairs:{first_id:number;second_id:number;status:string;correlation:number|null;observations?:number;first_date?:string;last_date?:string}[];notice:string};
const words=(v:string)=>v.toLowerCase().replace(/_/g," ");
export default function StockComparison({anchor}:{anchor:Item}){
 const [query,setQuery]=useState(""),[results,setResults]=useState<Item[]>([]),[items,setItems]=useState<Item[]>([]);
 const [report,setReport]=useState<Report|null>(null),[error,setError]=useState(""),[busy,setBusy]=useState(false);
 const request=useRef<AbortController|null>(null),searchRequest=useRef<AbortController|null>(null);
 useEffect(()=>()=>{request.current?.abort();searchRequest.current?.abort()},[]);
 function reset(){request.current?.abort();setBusy(false);setReport(null);setError("")}
 async function search(){
  searchRequest.current?.abort();const controller=new AbortController();searchRequest.current=controller;
  setResults([]);setError("");if(!query.trim())return;
  try{const res=await fetch("/api/v1/instruments?"+new URLSearchParams({q:query.trim(),limit:"20"}),{signal:controller.signal});
   if(!res.ok)throw Error();const found:Item[]=await res.json();if(!controller.signal.aborted)setResults(found.filter(v=>v.id!==anchor.id&&v.isin&&v.isin!==anchor.isin&&v.listing_status==="ACTIVE"&&v.series==="EQ"));
  }catch{if(!controller.signal.aborted)setError("Registry search unavailable.")}
 }
 async function run(){
  reset();const controller=new AbortController();request.current=controller;setBusy(true);
  const ids=[anchor.id,...items.map(v=>v.id)];
  try{const res=await fetch("/intelligence/api/v1/intelligence/research/stock-comparison?"+new URLSearchParams({instrument_ids:ids.join(",")}),{signal:controller.signal,cache:"no-store"});
   if(!res.ok)throw Error();const body:Report=await res.json();if(body.qualified!==false||body.items.length!==ids.length||body.items.some((v,i)=>v.id!==ids[i]))throw Error();
   if(!controller.signal.aborted)setReport(body);
  }catch{if(!controller.signal.aborted)setError("Comparison unavailable; no estimates substituted.")}
  finally{if(!controller.signal.aborted)setBusy(false)}
 }
 const label=(id:number)=>[anchor,...items].find(v=>v.id===id)?.symbol??String(id);
 return <ReportDialog title="Compare historical stock returns" className="panel glass" retainContent><p>Compare {anchor.symbol} with up to four other companies on matched adjusted sessions.</p>
 <div className="searchbar"><input aria-label="Comparison stock search" value={query} onChange={e=>{searchRequest.current?.abort();setResults([]);setQuery(e.target.value)}} onKeyDown={e=>e.key==="Enter"&&void search()} placeholder="Find another stock"/><button type="button" onClick={()=>void search()}>Find</button></div>
 {results.map(v=><button type="button" key={v.id} disabled={items.length>=4||items.some(x=>x.isin===v.isin)} onClick={()=>{reset();setItems(prev=>[...prev,v])}}>Add {v.exchange}:{v.symbol}</button>)}
 <p>{anchor.exchange}:{anchor.symbol}</p>{items.map(v=><button key={v.id} type="button" onClick={()=>{reset();setItems(prev=>prev.filter(x=>x.id!==v.id))}}>Remove {v.exchange}:{v.symbol}</button>)}
 <button type="button" className="secondary" disabled={!items.length||busy} onClick={()=>void run()}>{busy?"Comparing…":"Compare stocks"}</button>
 {error&&<p role="alert">{error}</p>}
 {report&&<><p role="status">{words(report.status)}</p><div className="tablewrap"><table><thead><tr><th>Pair</th><th>Correlation</th><th>Sessions</th><th>Evidence</th></tr></thead><tbody>{report.pairs.map(v=><tr key={v.first_id+":"+v.second_id}><td>{label(v.first_id)} / {label(v.second_id)}</td><td>{v.correlation??"—"}</td><td>{v.observations??"—"}</td><td>{words(v.status)}</td></tr>)}</tbody></table></div><p className="muted tiny">{report.notice}</p></>}
 </ReportDialog>
}
