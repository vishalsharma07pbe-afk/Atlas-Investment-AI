import {ReportDialog} from "./WorkspaceUI";
import {TAGS} from "./FundCoachCard";
import {attention,counts,homeFunds,TAG_ORDER,type Item,type Tag} from "./homeAttention";
import type {FundMovesSummary} from "./coachSession";

/** Every word the home summary adds sits here. */
export const HOME_TEXT={
 heading:"Your funds",
 sentence:(n:number,c:Record<Tag,number>)=>{
  const part:string[]=[];
  if(c.STRONG)part.push(c.STRONG+" doing well");
  if(c.STEADY)part.push(c.STEADY+" steady");
  if(c.WATCH)part.push(c.WATCH+" worth watching");
  if(c.FADING)part.push(c.FADING+" closer look");
  if(c.TOO_EARLY)part.push(c.TOO_EARLY+" too early");
  return "Of your "+n+" funds: "+part.join(", ")+".";
 },
 allSteady:(n:number)=>n===1?"Everything looks steady with your fund.":"Everything looks steady across your "+n+" funds.",
 item:{
  FADING:(name:string)=>name+" needs a closer look.",
  WATCH_EVENT:(name:string)=>name+" is worth watching after a reported change.",
  WATCH:(name:string)=>name+" has been behind similar funds, and we are watching it.",
  MOVE:(name:string)=>name+" has a step worth a look."
 } as Record<Item["kind"],(name:string)=>string>,
 seeAll:(n:number)=>"See all "+n+" funds",
 barLabel:"Your funds by how they are doing",
 words:{STRONG:"Doing well",STEADY:"Steady",WATCH:"Worth watching",FADING:"Closer look",TOO_EARLY:"Too early"} as Record<Tag,string>
};

type Holding=Parameters<typeof homeFunds>[0][number];
export default function CoachHome({holdings,summary,onOpen}:{holdings:Holding[];summary?:FundMovesSummary;onOpen:(id:number)=>void}){
 const funds=homeFunds(holdings,summary);
 if(!funds.length)return null;
 const c=counts(funds),items=attention(funds);
 return <section className="coach-home" aria-label={HOME_TEXT.heading}>
  <p className="coach-home-sentence"><strong>{c.TOO_EARLY||items.length?HOME_TEXT.sentence(funds.length,c):HOME_TEXT.allSteady(funds.length)}</strong></p>
  {(items.length>0||c.TOO_EARLY>0)&&<>
   <ol className="coach-home-bar" aria-label={HOME_TEXT.barLabel}>
    {TAG_ORDER.filter(t=>c[t]>0).map(t=><li key={t} className={TAGS[t].className} style={{flexGrow:c[t]}}><b aria-hidden="true">{TAGS[t].mark}</b> {HOME_TEXT.words[t]} {c[t]}</li>)}
   </ol>
   <ul className="coach-home-items">
    {items.slice(0,3).map(i=><li key={i.fund.id}><button type="button" className="secondary" onClick={()=>onOpen(i.fund.id)}>{HOME_TEXT.item[i.kind](i.fund.name)}</button></li>)}
   </ul>
  </>}
  <ReportDialog title={<>{HOME_TEXT.seeAll(funds.length)}</>}>
   <div className="atlas-fund-list">{funds.map(f=><div className="atlas-fund-row" key={f.id}><button type="button" className="atlas-report-trigger" data-atlas-close-report onClick={()=>onOpen(f.id)}><b aria-hidden="true">{TAGS[f.tag].mark}</b> {f.name}, {HOME_TEXT.words[f.tag]}</button></div>)}</div>
  </ReportDialog>
 </section>;
}
