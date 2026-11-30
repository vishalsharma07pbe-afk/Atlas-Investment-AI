// Versioned resumable private cases. No free-form data or original documents.
import {day,validate,type Ledger} from "./ledger";
import {privateId,privateDate,privateOption,strictObject} from "./familyFinance";
import {template,templateKeys,journeyJurisdictions,type TemplateKey} from "./journeyCatalog";
import {evidenceGate,ruleBundleVersion} from "./knowledgeGate";
export const stepStates=["Reviewed","Completed externally","Not applicable — confirmed externally","Issue found"] as const;
export type StepState=typeof stepStates[number];
export type StepReview={id:string;state:StepState;on:string;bundle:string;indexHash:string|null};
type EligibilityReview={on:string;bundle:string;indexHash:string|null};
export type JourneyCase={id:string;template:TemplateKey;version:number;jurisdiction:typeof journeyJurisdictions[number];startedOn:string;reviewOn:string|null;eligibility:"Unknown"|"Confirmed externally"|"Not eligible";eligibilityReview:EligibilityReview|null;reviews:StepReview[];archived:boolean;revision:number};
const maxDate=(v:unknown)=>{const d=privateDate(v);if(d>day())throw Error("Future observation");return d;};
const age=(a:string,b:string)=>(Date.parse(b)-Date.parse(a))/86400000;
const hash=(v:unknown):string|null=>{if(v===null)return null;if(typeof v!=="string"||!/^[a-f0-9]{64}$/.test(v))throw Error("Invalid evidence hash");return v;};
export function readJourneyCases(raw:unknown):JourneyCase[]{
 if(!Array.isArray(raw)||raw.length>100)throw Error("Journey limit");
 const rows=raw.map(v=>{
  const hasEligibilityReview=!!v&&typeof v==="object"&&Object.prototype.hasOwnProperty.call(v,"eligibilityReview");
  const x=strictObject(v,["id","template","version","jurisdiction","startedOn","reviewOn","eligibility","reviews","archived","revision",...(hasEligibilityReview?["eligibilityReview"]:[])]);
  const k=privateOption(x.template,templateKeys),t=template(k),startedOn=maxDate(x.startedOn),reviewOn=x.reviewOn===null?null:privateDate(x.reviewOn),jurisdiction=privateOption(x.jurisdiction,journeyJurisdictions);
  if(x.version!==t.version||typeof x.archived!=="boolean"||typeof x.revision!=="number"||!Number.isSafeInteger(x.revision)||x.revision<1||x.revision>1000000||reviewOn!==null&&reviewOn<startedOn||t.stateRequired&&jurisdiction==="India — national"||!t.stateRequired&&jurisdiction!=="India — national"||!Array.isArray(x.reviews)||x.reviews.length>t.steps.length)throw Error("Invalid journey case");
  const reviews=x.reviews.map(v=>{const r=strictObject(v,["id","state","on","bundle","indexHash"]),s=t.steps.find(s=>s.id===r.id),state=privateOption(r.state,stepStates),on=maxDate(r.on);
   if(!s||on<startedOn||typeof r.bundle!=="string"||!/^ATLAS-PRIVATE-RULES-20\d\d-\d\d-\d\d-v[1-9]\d*$/.test(r.bundle)||state==="Not applicable — confirmed externally"&&s.kind!=="Conditional review"||state==="Completed externally"&&s.kind!=="External action"||state==="Reviewed"&&s.kind==="External action")throw Error("Invalid step review");
   return {id:s.id,state,on,bundle:r.bundle,indexHash:hash(r.indexHash)};
  });
  if(new Set(reviews.map(r=>r.id)).size!==reviews.length)throw Error("Duplicate step review");
  const eligibility=privateOption(x.eligibility,["Unknown","Confirmed externally","Not eligible"] as const);
  let eligibilityReview:EligibilityReview|null=null;
  if(hasEligibilityReview&&x.eligibilityReview!==null){
   const e=strictObject(x.eligibilityReview,["on","bundle","indexHash"]),on=maxDate(e.on);
   if(eligibility==="Unknown"||on<startedOn||typeof e.bundle!=="string"||!/^ATLAS-PRIVATE-RULES-20\d\d-\d\d-\d\d-v[1-9]\d*$/.test(e.bundle))throw Error("Invalid eligibility review");
   eligibilityReview={on,bundle:e.bundle,indexHash:hash(e.indexHash)};
  }
  return {id:privateId(x.id),template:k,version:t.version,jurisdiction,startedOn,reviewOn,eligibility,eligibilityReview,reviews,archived:x.archived,revision:x.revision};
 });
 if(new Set(rows.map(r=>r.id)).size!==rows.length)throw Error("Duplicate journey");return rows;
}
function write(l:Ledger,c:JourneyCase){return validate({...l,operations:{...l.operations,journeyCases:[...(l.operations.journeyCases??[]).filter(r=>r.id!==c.id),c]}});}
function get(l:Ledger,id:string){const c=l.operations.journeyCases?.find(c=>c.id===id);if(!c)throw Error("Unknown journey");return c;}
export function startJourney(l:Ledger,k:TemplateKey,jurisdiction:JourneyCase["jurisdiction"],reviewOn:string|null,now=day()){
 return write(l,{id:crypto.randomUUID(),template:k,version:template(k).version,jurisdiction,startedOn:now,reviewOn,eligibility:"Unknown",eligibilityReview:null,reviews:[],archived:false,revision:1});
}
export function updateJourney(l:Ledger,id:string,input:{reviewOn:string|null;eligibility:JourneyCase["eligibility"];archived:boolean},reconfirm=false,now=day()){
 const c=get(l,id),changed=input.eligibility!==c.eligibility||reconfirm;
 if(changed&&c.archived)throw Error("Resume case before changing eligibility");
 const eligibilityReview=input.eligibility==="Unknown"?null:changed?{on:now,bundle:ruleBundleVersion,indexHash:l.operations.evidenceState?.hash??null}:c.eligibilityReview;
 return write(l,{...c,...input,eligibilityReview,revision:c.revision+1});
}
export function removeJourney(l:Ledger,id:string){get(l,id);return validate({...l,operations:{...l.operations,journeyCases:(l.operations.journeyCases??[]).filter(c=>c.id!==id)}});}
export function reviewJourneyStep(l:Ledger,id:string,stepId:string,state:StepState|null,now=day()){
 const c=get(l,id),s=template(c.template).steps.find(x=>x.id===stepId);
 if(!s||c.archived)throw Error("Journey inactive");
 const gate=evidenceGate(l,[s.source],now);
 if(state!==null&&state!=="Issue found"&&!gate.allowed&&!s.urgent)throw Error("Current official evidence required");
 const reviews=c.reviews.filter(r=>r.id!==stepId);
 if(state!==null)reviews.push({id:stepId,state,on:now,bundle:ruleBundleVersion,indexHash:l.operations.evidenceState?.hash??null});
 return write(l,{...c,reviews,revision:c.revision+1});
}
export function journeyStatus(l:Ledger,c:JourneyCase,now=day()){
 const t=template(c.template),index=l.operations.evidenceState?.hash??null;
 const steps=t.steps.map(s=>{
  const r=c.reviews.find(r=>r.id===s.id),gate=evidenceGate(l,[s.source],now),fresh=!!r&&age(r.on,now)>=0&&age(r.on,now)<=30&&r.bundle===ruleBundleVersion&&r.indexHash===index;
  const done=gate.allowed&&fresh&&!!r&&(r.state==="Not applicable — confirmed externally"||(s.kind==="External action"?r.state==="Completed externally":r.state==="Reviewed"));
  return {...s,review:r,gate,fresh,done,issue:r?.state==="Issue found"};
 });
 const completed=steps.filter(s=>s.done).length,issues=steps.filter(s=>s.issue).length,blocked=steps.filter(s=>!s.gate.allowed).length;
 const er=c.eligibilityReview,eligibilityCurrent=!!er&&age(er.on,now)>=0&&age(er.on,now)<=30&&er.bundle===ruleBundleVersion&&er.indexHash===index;
 const notEligibleCurrent=c.eligibility==="Not eligible"&&eligibilityCurrent;
 const next=notEligibleCurrent?undefined:steps.find(s=>s.urgent&&s.review?.state!=="Completed externally")??steps.find(s=>s.issue)??steps.find(s=>!s.done);
 const finished=completed===steps.length&&c.eligibility==="Confirmed externally"&&eligibilityCurrent&&!issues&&!blocked;
 const legacy=t.legacy?l.journeys.find(j=>j.journey===t.legacy)?.checked??[]:[];
 return {steps,completed,total:steps.length,issues,blocked,next,finished,legacy,eligibility:c.eligibility,eligibilityCurrent,notEligibleCurrent};
}
export function journeyReminders(l:Ledger,now:string,horizon=30){
 const end=new Date(Date.parse(now+"T00:00:00Z")+horizon*86400000).toISOString().slice(0,10);
 return (l.operations.journeyCases??[]).flatMap(c=>{
  if(c.archived||!c.reviewOn||c.reviewOn>end)return [];
  const s=journeyStatus(l,c,now);if(s.finished||s.notEligibleCurrent)return [];
  return [{id:c.id,date:c.reviewOn,title:template(c.template).title+" — review",revision:[c.revision,s.completed,s.blocked,s.eligibilityCurrent?1:0].join(":")}];
 });
}
