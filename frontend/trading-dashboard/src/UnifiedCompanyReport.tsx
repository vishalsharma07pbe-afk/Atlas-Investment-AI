import QuantStockReview,{type QuantReview} from "./QuantStockReview";
import {BracketView,type BracketEvidence} from "./BracketResearchView";
import OfficialSectorView,{type OfficialSectorEvidence} from "./OfficialSectorView";
import SectorPriceView,{type SectorPriceEvidence} from "./SectorPriceView";
import {useEffect,useState} from "react";
import PledgeEvidenceView,{type PledgeEvidence} from "./PledgeEvidenceView";
import FinancialFilingView,{type FilingEvidence} from "./FinancialFilingView";
import CompanyEvidenceCard,{type CompanyEvidence} from "./CompanyEvidenceCard";
type OfficialReceipt={source_url:string;source_sha256:string;filing_date?:string;document_date?:string;subject?:string;topics?:string[];revised?:boolean;deal_type?:string;matched_count?:number;unattributed_count?:number;rows?:{row?:number;id?:string;category?:string;side:string;quantity:number;mode?:string;market_transaction?:boolean;trade_date?:string;to_date?:string;reported_value_inr:string}[]};
type FinSight={official_disclosures?:{groups:Record<string,{status:string;receipts:OfficialReceipt[]}>;notice:string};official_announcement_leads?:{status:string;receipt_count:number;unattributed_row_count:number;events:{id:string;subject:string;published_at:string;topics:string[];source_url:string}[];notice:string};status:string;review_findings:string[];news_clusters:{headline:string;article_ids:string[];topics:string[]}[];ownership_status:string;ownership_period:string|null;actual_review_providers:string[];reported_deal_venues:string[];evidence_fingerprint:string;notice:string};
type Report={finsight_research?:FinSight;quantitative_factor_review?:QuantReview;bracket_research?:(BracketEvidence&{exchange:string;id:number;horizon:string})[];official_sector_benchmarks?:OfficialSectorEvidence[];sector_price_context?:SectorPriceEvidence[];independent_financial_evidence?:FilingEvidence|null;independent_pledge_evidence?:PledgeEvidence|null;isin:string;status:string;observations:{id:number;exchange:string;symbol:string;horizon:string;as_of:string;close:number|null;qualification_status:string}[];observed_venues:string[];review_findings:string[];company_evidence:CompanyEvidence|null;venue_observations?:{exchange:string;id:number;as_of:string|null;close:number|null;security_state:string;turnover_proxy_cr:number|null}[];news_evidence?:{source_exchange:string;retrieved_at:string;articles:{id:string;headline:string;url:string;published_at:string;topics:string[]}[];notice:string}|null;ai_review:{reviews:{provider:string;role?:string;findings:{statement:string;evidence_ids:string[]}[]}[];reviewed_at:string;notice:string}|null;notice:string};
const words=(s:string)=>s.toLowerCase().replace(/_/g," ");
export default function UnifiedCompanyReport({isin}:{isin:string}){
 const [report,setReport]=useState<Report|null>(null),[status,setStatus]=useState("Loading current company research…");
 useEffect(()=>{const controller=new AbortController();let active=true;
 setReport(null);setStatus("Loading current company research…");
 async function load(){try{
 const response=await fetch("/intelligence/api/v1/intelligence/research/overview",{cache:"no-store",signal:controller.signal});
 if(!response.ok)throw Error();
 const snapshot=await response.json();const item=snapshot.company_reports?.items?.[isin];
 if(!active)return;
 if(!snapshot.enabled||!item||item.isin!==isin||!Array.isArray(item.observations)){setStatus("No current unified company research in the saved shortlist.");return;}
 setReport(item);setStatus("");
 }catch{if(active)setStatus("Unified company research unavailable.");}}
 void load();return()=>{active=false;controller.abort();};
 },[isin]);
 if(!report)return <p className="muted tiny" role="status">{status}</p>;
 if(report.isin!==isin)return null;
 return <section aria-label="Unified company research"><div className="sectionhead"><div><small className="section-kicker">ONE COMPANY · EXCHANGE-AWARE</small><h3>{report.isin} · {report.observed_venues.join(" + ")}</h3></div><span className="tag">RESEARCH ONLY</span></div>
 <div className="tablewrap"><table><thead><tr><th>Horizon</th><th>Venue</th><th>Observation date</th><th>Close</th><th>Assessment</th></tr></thead><tbody>{report.observations.map(r=><tr key={r.horizon+":"+r.exchange+":"+r.id+":"+r.as_of}><td>{words(r.horizon)}</td><td>{r.exchange}</td><td>{r.as_of}</td><td>{r.close==null?"—":"₹"+r.close.toFixed(2)}</td><td>{words(r.qualification_status)}</td></tr>)}</tbody></table></div>
 {report.review_findings.length>0&&<details><summary>Company review findings</summary><ul>{report.review_findings.map(f=><li key={f}>{words(f)}</li>)}</ul></details>}
 {!!report.venue_observations?.length&&<details><summary>All sampled venue observations</summary>{report.venue_observations.map(v=><p key={v.exchange+":"+v.id}>{v.exchange} · {v.as_of??"No validated close"} · {words(v.security_state)}{v.turnover_proxy_cr!=null?" · ₹"+v.turnover_proxy_cr.toFixed(2)+" cr historical turnover proxy":""}</p>)}</details>}
 {report.bracket_research?.map(r=><BracketView key={r.horizon+":"+r.exchange+":"+r.id+":"+r.as_of} report={r} label={words(r.horizon)+" · "+r.exchange}/>)}
 {report.official_sector_benchmarks?.map(r=><OfficialSectorView key={r.exchange+":"+r.id+":"+r.as_of} report={r}/>)}
 {report.sector_price_context?.map(r=><SectorPriceView key={r.exchange+":"+r.id+":"+r.as_of} report={r}/>)}
 {report.independent_financial_evidence&&<FinancialFilingView report={report.independent_financial_evidence}/>}
 {report.independent_pledge_evidence&&<PledgeEvidenceView report={report.independent_pledge_evidence}/>}
 {report.finsight_research&&<details><summary>Autonomous evidence review</summary><p>{words(report.finsight_research.status)} · {report.finsight_research.actual_review_providers.length} actual AI reviewers · ownership {words(report.finsight_research.ownership_status)}</p><p>Locally reported deal venues: {report.finsight_research.reported_deal_venues.join(", ")||"Unavailable"}</p>{report.finsight_research.news_clusters.map((v,i)=><p key={i}>{v.headline} · {v.article_ids.length} distinct headline records · {v.topics.map(words).join(", ")||"Unclassified"}</p>)}<p className="muted tiny">{report.finsight_research.notice}</p></details>}
 {report.quantitative_factor_review&&<QuantStockReview review={report.quantitative_factor_review}/>}
 <CompanyEvidenceCard evidence={report.company_evidence??undefined} status={report.company_evidence?"ENABLED":"UNAVAILABLE"}/>
 {report.news_evidence&&<details><summary>Shared company headlines · {report.news_evidence.source_exchange} source</summary>{report.news_evidence.articles.map(a=><p key={a.id}><a href={a.url} target="_blank" rel="noreferrer">{a.headline}</a><small> · {a.published_at}</small></p>)}<p className="muted tiny">{report.news_evidence.notice}</p></details>}
 {report.ai_review?.reviews.length?<details><summary>Shared company AI evidence review · {report.ai_review.reviews.length} providers</summary>{report.ai_review.reviews.map(r=><div key={r.provider}><strong>{r.provider}</strong><ul>{r.findings.map((f,i)=><li key={i}>{f.statement}</li>)}</ul></div>)}<p className="muted tiny">{report.ai_review.notice}</p></details>:<p className="muted tiny">Shared company AI review pending or unavailable.</p>}
 {report.finsight_research?.official_announcement_leads&&<details><summary>Official announcement leads</summary><p>{words(report.finsight_research.official_announcement_leads.status)} · {report.finsight_research.official_announcement_leads.receipt_count} receipts · {report.finsight_research.official_announcement_leads.unattributed_row_count} unattributed rows</p>{report.finsight_research.official_announcement_leads.events.map(v=><p key={v.id}>{v.published_at} · <a href={v.source_url} target="_blank" rel="noreferrer">{v.subject}</a> · {v.topics.map(words).join(", ")||"Unclassified"}</p>)}<p className="muted tiny">{report.finsight_research.official_announcement_leads.notice}</p></details>}
 {report.finsight_research?.official_disclosures&&<details><summary>Official company disclosure evidence</summary>{Object.entries(report.finsight_research.official_disclosures.groups).map(([kind,group])=><section key={kind}><h4>{words(kind)} · {words(group.status)}</h4>{group.receipts.map(r=><div key={r.source_sha256}><p><a href={r.source_url} target="_blank" rel="noreferrer">{r.filing_date??r.document_date??r.deal_type??"Source receipt"}</a>{r.revised?" · revised filing; do not aggregate":""}{r.subject?" · "+r.subject:""}</p>{r.topics?.length?<p>{r.topics.map(words).join(", ")}</p>:null}{r.unattributed_count!=null&&<p>{r.matched_count} matched · {r.unattributed_count} unattributed rows</p>}{r.rows?.map((v,i)=><p key={v.id??v.row??i}>{v.to_date??v.trade_date} · {v.category??""} {words(v.side)} · {v.quantity.toLocaleString("en-IN")} · ₹{v.reported_value_inr}{v.mode?" · "+v.mode:""}{v.market_transaction?" · reported market transaction":""}</p>)}</div>)}</section>)}<p className="muted tiny">{report.finsight_research.official_disclosures.notice}</p></details>}
 <p className="muted tiny">{report.notice}</p></section>;
}
