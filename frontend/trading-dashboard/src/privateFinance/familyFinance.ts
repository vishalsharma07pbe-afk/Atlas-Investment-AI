// Local household assumptions, not other owners' financial records.
// No names, contact information, account identifiers, cross-profile reads,
// invitations or payment instructions. Every shared plan needs explicit consent.
import {day,validate,type Ledger} from "./ledger";
export const familyPurposes=["Household essentials","Education","Caregiving","Home","Emergency reserve","Retirement","Other shared goal"] as const;
export const familyRoles=["Adult","Dependent","Other consenting participant"] as const;
export type FamilyMember={id:string;role:typeof familyRoles[number];monthlyContribution:number;consentOn:string};
export type FamilyPlan={id:string;purpose:typeof familyPurposes[number];goalId:string|null;monthlyTarget:number;members:FamilyMember[];ownerContribution:number;reviewedOn:string};
const MAX=100000000000;
export function strictObject(v:unknown,keys:string[]):Record<string,unknown>{if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!==[...keys].sort().join(","))throw Error("Unexpected private fields");return v as Record<string,unknown>;}
export function privateId(v:unknown):string{if(typeof v!=="string"||!/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(v))throw Error("Invalid anonymous alias");return v;}
export function privateAmount(v:unknown,min=0):number{if(typeof v!=="number"||!Number.isSafeInteger(v)||v<min||v>MAX)throw Error("Invalid amount");return v;}
export function privateDate(v:unknown):string{if(typeof v!=="string"||!/^20\d\d-\d\d-\d\d$/.test(v)||!Number.isFinite(Date.parse(v))||new Date(v+"T00:00:00Z").toISOString().slice(0,10)!==v)throw Error("Invalid date");return v;}
export function privateOption<T extends string>(v:unknown,opts:readonly T[]):T{if(typeof v!=="string"||!opts.includes(v as T))throw Error("Unsupported option");return v as T;}
export function readFamilyPlans(raw:unknown):FamilyPlan[]{
 if(!Array.isArray(raw)||raw.length>100)throw Error("Family plan limit");
 const rows=raw.map(v=>{
 const p=strictObject(v,["id","purpose","goalId","monthlyTarget","members","ownerContribution","reviewedOn"]),reviewedOn=privateDate(p.reviewedOn);
 if(reviewedOn>day()||!Array.isArray(p.members)||p.members.length>20)throw Error("Invalid family review");
 const members=p.members.map(v=>{const m=strictObject(v,["id","role","monthlyContribution","consentOn"]),consentOn=privateDate(m.consentOn);if(consentOn>reviewedOn)throw Error("Consent required before review");const role=privateOption(m.role,familyRoles),monthlyContribution=privateAmount(m.monthlyContribution);if(role==="Dependent"&&monthlyContribution!==0)throw Error("No expected contribution from dependent");return {id:privateId(m.id),role,monthlyContribution,consentOn};});
 if(new Set(members.map(m=>m.id)).size!==members.length)throw Error("Duplicate participant");
 return {id:privateId(p.id),purpose:privateOption(p.purpose,familyPurposes),goalId:p.goalId===null?null:privateId(p.goalId),monthlyTarget:privateAmount(p.monthlyTarget,1),ownerContribution:privateAmount(p.ownerContribution),members,reviewedOn};
 });
 if(new Set(rows.map(p=>p.id)).size!==rows.length)throw Error("Duplicate plan");return rows;
}
export function validateFamilyLinks(l:Ledger){
 const goals=new Set(l.goals.map(g=>g.id)),links=(l.operations.familyPlans??[]).flatMap(p=>p.goalId?[p.goalId]:[]);
 if(links.some(id=>!goals.has(id))||new Set(links).size!==links.length)throw Error("Resolve linked family plan before changing goal");
}
export function saveFamilyPlan(l:Ledger,p:FamilyPlan){
 const prior=l.operations.familyPlans?.find(x=>x.id===p.id);
 if(prior&&(prior.purpose!==p.purpose||prior.goalId!==p.goalId||prior.monthlyTarget!==p.monthlyTarget||prior.ownerContribution!==p.ownerContribution)&&p.members.length)throw Error("Changed assumptions require renewed participant consent");
 return validate({...l,operations:{...l.operations,familyPlans:[...(l.operations.familyPlans??[]).filter(r=>r.id!==p.id),p]}});}
export function removeFamilyPlan(l:Ledger,id:string){return validate({...l,operations:{...l.operations,familyPlans:(l.operations.familyPlans??[]).filter(p=>p.id!==id)}});}
export function familyPlanSummary(p:FamilyPlan,now=day()){
 const age=(d:string)=>(Date.parse(now)-Date.parse(d))/86400000;
 const current=age(p.reviewedOn)>=0&&age(p.reviewedOn)<=30;
 const valid=p.members.filter(m=>age(m.consentOn)>=0&&age(m.consentOn)<=30);
 const expected=valid.reduce((n,m)=>n+m.monthlyContribution,0);
 return {current,expected,staleMembers:p.members.length-valid.length,ownerGap:Math.max(0,p.monthlyTarget-p.ownerContribution),plannedGap:current&&valid.length===p.members.length?Math.max(0,p.monthlyTarget-p.ownerContribution-expected):null};
}
// Shared snapshot is a selected aggregate only: no ledger, member aliases,
// account values, goals' saved balances, transaction IDs or household history.
export type FamilySnapshot={version:1;asOf:string;purpose:FamilyPlan["purpose"];monthlyTarget:number;ownerContribution:number|null;expectedContribution:number|null};
export function readFamilySnapshot(v:unknown):FamilySnapshot{
 const p=strictObject(v,["version","asOf","purpose","monthlyTarget","ownerContribution","expectedContribution"]);
 if(p.version!==1)throw Error("Unsupported snapshot");const asOf=privateDate(p.asOf);if(asOf>day())throw Error("Future snapshot");
 return {version:1,asOf,purpose:privateOption(p.purpose,familyPurposes),monthlyTarget:privateAmount(p.monthlyTarget,1),ownerContribution:p.ownerContribution===null?null:privateAmount(p.ownerContribution),expectedContribution:p.expectedContribution===null?null:privateAmount(p.expectedContribution)};
}
export function createFamilySnapshot(p:FamilyPlan,options:{owner:boolean;expected:boolean;consent:boolean},now=day()):FamilySnapshot{
 const s=familyPlanSummary(p,now);
 if(!options.consent||!s.current||options.expected&&s.staleMembers)throw Error("Current review and sharing consent required");
 return readFamilySnapshot({version:1,asOf:now,purpose:p.purpose,monthlyTarget:p.monthlyTarget,ownerContribution:options.owner?p.ownerContribution:null,expectedContribution:options.expected?privateAmount(s.expected):null});
}
