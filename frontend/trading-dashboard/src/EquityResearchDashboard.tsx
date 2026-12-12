import {CatalogSearchDialog,financialTone} from "./WorkspaceUI";
import {useEffect,useRef,useState} from "react";

type Instrument={instrument_key:string;exchange_code:string;isin:string|null;trading_symbol:string;display_name?:string|null;instrument_type?:string|null};
type Section={status:"AVAILABLE"|"UNAVAILABLE";data:any;error:string|null;source?:{provider:string;retrieved_at:string;endpoint:string}|null};
type Report={isin:string;instrument_key:string|null;generated_at:string;coverage:{available_sections:number;total_sections:number};sections:Record<string,Section>;interpretation:Record<string,string>;notice:string};
type Article={instrument_key:string;headline:string;summary:string;url:string;published_at:string;sentiment:string};
type FlowRow={observed_at:string;buy_amount:number;sell_amount:number;net_amount:number|null};
type Flows={interval:string;participants:Record<"fii"|"dii",Section>};

const value=(input:unknown)=>input==null?"—":typeof input==="number"?new Intl.NumberFormat("en-IN",{maximumFractionDigits:2}).format(input):String(input);
const label=(input:string)=>input.replace(/_/g," ").replace(/\b\w/g,c=>c.toUpperCase());

export default function EquityResearchDashboard({initialQuery=""}:{initialQuery?:string}={}){
 const [query,setQuery]=useState(initialQuery);const [suggestions,setSuggestions]=useState<Instrument[]>([]);const [selected,setSelected]=useState<Instrument|null>(null);
 const [report,setReport]=useState<Report|null>(null);const [news,setNews]=useState<Article[]>([]);const [flows,setFlows]=useState<Flows|null>(null);
 const [loading,setLoading]=useState(false);const [error,setError]=useState("");const sequence=useRef(0);const researchSequence=useRef(0);
 useEffect(()=>()=>{researchSequence.current++;sequence.current++;},[]);
 useEffect(()=>{const current=++sequence.current;const term=query.trim();if(!term||selected?.trading_symbol===term.toUpperCase()){setSuggestions([]);return;}const timer=setTimeout(async()=>{try{const response=await fetch("/api/v1/instruments/search?q="+encodeURIComponent(term));if(!response.ok)throw Error();const rows:Instrument[]=await response.json();if(current===sequence.current)setSuggestions(rows.filter(x=>x.isin).slice(0,10));}catch{if(current===sequence.current)setSuggestions([]);}},180);return()=>clearTimeout(timer);},[query,selected?.trading_symbol]);
 async function load(item:Instrument){
  if(!item.isin)return;
  const current=++researchSequence.current;++sequence.current;
  setSelected(item);setQuery(item.trading_symbol);setSuggestions([]);setLoading(true);setError("");setReport(null);setNews([]);setFlows(null);
  const currentRequest=()=>current===researchSequence.current;
  const companyUrl=`/intelligence/api/v1/intelligence/p1/companies/${encodeURIComponent(item.isin)}?instrument_key=${encodeURIComponent(item.instrument_key)}`;
  const newsUrl=`/intelligence/api/v1/intelligence/p1/news?instrument_keys=${encodeURIComponent(item.instrument_key)}&page_size=12`;
  // Optional lanes cannot fail or delay the primary company evidence.
  async function optional(url:string,apply:(body:any)=>void){try{const response=await fetch(url);if(response.ok){const body=await response.json();if(currentRequest())apply(body);}}catch{/* unavailable remains empty */}}
  void optional(newsUrl,body=>setNews(Array.isArray(body?.articles)?body.articles.filter((a:Article)=>a.instrument_key===item.instrument_key):[]));
  void optional("/intelligence/api/v1/intelligence/p1/institutional-activity?interval=1D",body=>setFlows(body));
  try{
   const response=await fetch(companyUrl);const body=await response.json().catch(()=>null);
   if(!response.ok||!body)throw Error("Company research is unavailable.");
   if(body.isin!==item.isin||body.instrument_key!==item.instrument_key)throw Error("Company evidence identity mismatch.");
   if(currentRequest())setReport(body);
  }catch(error){if(currentRequest())setError(error instanceof Error?error.message:"Company research is unavailable.");}
  finally{if(currentRequest())setLoading(false);}
 }
 const profile=report?.sections.profile?.data;const ratios=report?.sections.ratios?.data as any[]|undefined;const income=report?.sections.income_statement?.data;const balance=report?.sections.balance_sheet?.data;const cash=report?.sections.cash_flow?.data;const ownership=report?.sections.shareholding?.data as any[]|undefined;const actions=report?.sections.corporate_actions?.data as any[]|undefined;const peers=report?.sections.competitors?.data as any[]|undefined;
 return <section className="p1-research" aria-label="Company research and institutional intelligence">
  <section className="panel glass p1-hero"><div><small className="section-kicker">P1 · VERIFIED COMPANY RESEARCH</small><h2>Fundamentals, valuation, ownership &amp; events</h2><p>Choose a listed company to combine provider statements, sector comparisons, shareholding history, corporate actions and cited news.</p></div><span className="tag">EVIDENCE · NOT ADVICE</span>
   <div className="p1-search"><CatalogSearchDialog title="Choose research company" inputLabel="Company research search" value={query} selection={selected?.display_name??selected?.trading_symbol}
    onChange={value=>{researchSequence.current++;sequence.current++;setSuggestions([]);setQuery(value);setSelected(null);setReport(null);setNews([]);setFlows(null);setError("");setLoading(false);}} placeholder="Search company, symbol or ISIN"
    results={suggestions.map(item=><button type="button" data-atlas-close-report key={item.instrument_key} onClick={()=>void load(item)}><strong>{item.trading_symbol}</strong><span>{item.exchange_code}</span><small>{item.display_name||item.isin}</small></button>)}/><button className="primary" type="button" disabled={!selected||loading} onClick={()=>selected&&void load(selected)}>{loading?"Loading evidence…":"Refresh research"}</button></div>
  </section>
  {error&&<div className="research-error" role="alert"><span>!</span><div><strong>Research unavailable</strong><p>{error}</p></div></div>}
  {!report&&!loading?<section className="panel glass p1-empty"><strong>Select a company from the suggestions</strong><p>ATLAS will show only fields returned by the authorized provider. Missing sections stay visibly unavailable.</p></section>:null}
  {report&&<>
   <section className="panel glass p1-company-head"><div><small>{selected?.exchange_code} · {report.isin}</small><h2>{selected?.display_name||selected?.trading_symbol}</h2><p>{profile?.company_profile||"Company description was not supplied."}</p></div><div><span>Sector</span><strong>{profile?.sector||"Not supplied"}</strong><small>{report.coverage.available_sections}/{report.coverage.total_sections} evidence sections available</small></div></section>
   <div className="p1-ratio-grid">{ratios?.map(row=><article className="glass" key={row.name}><span>{row.name}</span><strong>{value(row.company_value)}{row.unit==="PERCENT"?"%":""}</strong><small>Sector {value(row.sector_value)}{row.unit==="PERCENT"?"%":""}</small><em className={(row.relative_difference_percent||0)<=0?"positive":""}>{row.relative_difference_percent==null?"No comparison":`${row.relative_difference_percent>0?"+":""}${row.relative_difference_percent}% vs sector`}</em></article>)}</div>
   <div className="p1-grid">
    <Statement title="Income statement" units={income?.units_in} rows={income?.income_statement}/><Balance title="Balance sheet" units={balance?.units_in} rows={balance?.history}/><Statement title="Cash flow" units={cash?.units_in} rows={cash?.cash_flow}/>
    <section className="panel glass p1-card"><header><small className="section-kicker">OWNERSHIP TREND</small><h3>Shareholding pattern</h3></header>{ownership?.length?<div className="p1-list">{ownership.map(row=><div key={row.category}><strong>{label(row.category)}</strong><span>{row.history?.[0]?`${value(row.history[0].value)}% · ${row.history[0].period}`:"—"}</span></div>)}</div>:<Unavailable section={report.sections.shareholding}/>}</section>
    <section className="panel glass p1-card"><header><small className="section-kicker">CORPORATE EVENTS</small><h3>Recent actions</h3></header>{actions?.length?<div className="p1-events">{actions.slice(0,8).map((row,index)=><article key={index}><strong>{row.name}</strong><span>{row.expiry_date||"Date not supplied"}</span><small>{row.event_details?.map((x:any)=>`${x.name}: ${x.value}`).slice(0,3).join(" · ")}</small></article>)}</div>:<Unavailable section={report.sections.corporate_actions}/>}</section>
    <section className="panel glass p1-card"><header><small className="section-kicker">SECTOR CONTEXT</small><h3>Comparable companies</h3></header>{peers?.length?<div className="p1-list">{peers.slice(0,8).map((row,index)=><div key={row.isin||index}><strong>{row.company_name||row.name||row.isin||"Company"}</strong><span>{row.sector||"Sector not supplied"}</span></div>)}</div>:<Unavailable section={report.sections.competitors}/>}</section>
   </div>
   <section className="panel glass p1-card"><header><small className="section-kicker">AUTHORIZED NEWS · CITED</small><h3>Company news &amp; events</h3></header>{news.length?<div className="p1-news">{news.map(item=><a href={item.url} target="_blank" rel="noreferrer" key={item.url}><span>{new Date(item.published_at).toLocaleString("en-IN")}</span><strong>{item.headline}</strong><p>{item.summary}</p><small>Open source article ↗ · Sentiment not analyzed</small></a>)}</div>:<p className="muted tiny">No provider article was returned for the recent-news window.</p>}</section>
   <section className="panel glass p1-card"><header><small className="section-kicker">MARKET-WIDE INSTITUTIONAL ACTIVITY</small><h3>FII / DII cash flows</h3><p>Aggregate NSE cash activity—not evidence of trades in {selected?.trading_symbol}.</p></header><div className="p1-flow-grid">{(["fii","dii"] as const).map(kind=>{const rows=flows?.participants[kind]?.data as FlowRow[]|undefined;const latest=rows?.[0];return <article key={kind}><span>{kind.toUpperCase()}</span><strong className={financialTone(latest?.net_amount)}>{latest?.net_amount==null?"Unavailable":`${latest.net_amount>=0?"Net buying":"Net selling"} ${value(Math.abs(latest.net_amount))}`}</strong><small>{latest?`${new Date(latest.observed_at).toLocaleDateString("en-IN")} · Buy ${value(latest.buy_amount)} · Sell ${value(latest.sell_amount)}`:flows?.participants[kind]?.error||"Not loaded"}</small></article>})}</div></section>
   <p className="research-disclaimer">{report.notice} Ratio comparisons are not fair-value estimates. News sentiment is intentionally not inferred.</p>
  </>}
 </section>;
}

function Statement({title,units,rows}:{title:string;units?:string;rows?:any[]}){return <section className="panel glass p1-card"><header><small className="section-kicker">FINANCIAL STATEMENT</small><h3>{title}</h3><p>{units?`₹ ${units}`:"Units not supplied"}</p></header>{rows?.length?<div className="p1-list">{rows.map(row=><div key={row.category}><strong>{label(row.category)}</strong><span>{row.history?.[0]?`${value(row.history[0].value)} · ${row.history[0].period}`:"—"}</span></div>)}</div>:<p className="muted tiny">Statement summary unavailable.</p>}</section>}
function Balance({title,units,rows}:{title:string;units?:string;rows?:any[]}){const latest=rows?.[0];return <section className="panel glass p1-card"><header><small className="section-kicker">FINANCIAL STATEMENT</small><h3>{title}</h3><p>{units?`₹ ${units}`:"Units not supplied"}</p></header>{latest?<div className="p1-list"><div><strong>Total assets</strong><span>{value(latest.total_asset)}</span></div><div><strong>Total liabilities</strong><span>{value(latest.total_liability)}</span></div><div><strong>Period</strong><span>{latest.period}</span></div></div>:<p className="muted tiny">Balance-sheet summary unavailable.</p>}</section>}
function Unavailable({section}:{section?:Section}){return <p className="muted tiny">{section?.error?.replace(/_/g," ")||"No records supplied."}</p>}
