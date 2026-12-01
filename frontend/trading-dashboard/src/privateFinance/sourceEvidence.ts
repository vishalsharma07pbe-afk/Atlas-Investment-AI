// Only explicit owner-approved random aliases and exporter-reported correlation
// tokens. No names, raw references, account numbers or network. A UUID is not
// proof of ownership or authenticity; the user must approve the source first.
import {activeEntries,undoDuplicate,day,isCreditMethod,isDebit,isReceipt,validate,type Ledger,type Correction} from "./ledger";
import {walletLegs,walletSourceLabel} from "./wallets";
import type {Capture} from "./ingestion";
import type {Match} from "./operations";
const gap=(a:string,b:string)=>(Date.parse(b+"T00:00:00Z")-Date.parse(a+"T00:00:00Z"))/86400000;
function groups(captures:Capture[]){
 const result=new Map<string,Capture[]>();
 for(const c of captures){const key=c.evidence?.transferAlias;if(!key)continue;const list=result.get(key)??[];list.push(c);result.set(key,list);}
 return result;
}
// Explicit signed correlation may span several source kinds. Do not infer a
// duplicate from similar values or from a repeated source alias alone.
function duplicateGroup(rows:Capture[]):Capture[]|null{
 if(rows.length<2||rows.length>5||rows.some(c=>c.evidence?.relation!=="Duplicate observation"||!c.signer||c.signer!==rows[0].signer)||new Set(rows.map(c=>c.source)).size!==rows.length||new Set(rows.map(c=>c.evidence!.sourceAlias)).size!==rows.length)return null;
 const first=rows[0].event;
 if(rows.some(c=>c.event.kind!==first.kind||c.event.date!==first.date||c.event.method!==first.method||c.event.paise!==first.paise))return null;
 return rows.filter(c=>c.status==="Confirmed").sort((a,b)=>a.event.id.localeCompare(b.event.id));
}
type AutomaticKind="Duplicate"|"Self transfer"|"Transfer with fee"|"Transfer reversal"|"Card settlement";
function pair(rows:Capture[]):[Capture,Capture,AutomaticKind]|null{
 if(rows.length!==2||rows.some(c=>c.status!=="Confirmed"||!c.evidence))return null;
 // A duplicate token is a signed exporter assertion, not a similarity guess.
 if(rows.every(c=>c.evidence?.relation==="Duplicate observation")){
  const [a,b]=[...rows].sort((a,b)=>a.event.id.localeCompare(b.event.id));
  if(!a.signer||a.signer!==b.signer||a.source===b.source||a.evidence!.sourceAlias===b.evidence!.sourceAlias||a.event.kind!==b.event.kind||a.event.date!==b.event.date||a.event.method!==b.event.method||a.event.paise!==b.event.paise)return null;
  return [a,b,"Duplicate"];
 }
 const a=rows.find(c=>isDebit(c.event.kind)),b=rows.find(c=>isReceipt(c.event.kind));
 if(!a||!b||a.signer!==b.signer||gap(a.event.date,b.event.date)<0||gap(a.event.date,b.event.date)>7||isCreditMethod(a.event.method)||a.evidence!.relation!==b.evidence!.relation)return null;
 const relation=a.evidence!.relation,same=a.evidence!.sourceAlias===b.evidence!.sourceAlias;
 if(!relation)return !same&&a.event.paise===b.event.paise&&!isCreditMethod(b.event.method)?[a,b,"Self transfer"]:null;
 // New explicit relations must be authenticated by the separately pinned exporter.
 if(!a.signer||a.event.kind!=="Unclassified debit"||b.event.kind!=="Unclassified credit")return null;
 if(relation==="Fee transfer"&&!same&&!isCreditMethod(b.event.method)&&a.event.paise>b.event.paise)return [a,b,"Transfer with fee"];
 if(relation==="Returned transfer"&&same&&!isCreditMethod(b.event.method)&&a.event.paise===b.event.paise)return [a,b,"Transfer reversal"];
 if(relation==="Card repayment"&&!same&&isCreditMethod(b.event.method)&&a.event.paise===b.event.paise)return [a,b,"Card settlement"];
 return null;
}
// One signed debit, one or more explicitly correlated receipts. Pending
// observations may become confirmed later but never contribute to clearing.
function split(rows:Capture[]){
 if(rows.length<2||rows.length>51||rows.some(c=>c.evidence?.relation!=="Split transfer"||!c.signer||c.signer!==rows[0].signer||isCreditMethod(c.event.method)))return null;
 const debits=rows.filter(c=>c.event.kind==="Unclassified debit"),credits=rows.filter(c=>c.event.kind==="Unclassified credit");
 if(debits.length!==1||credits.length!==rows.length-1)return null;
 const a=debits[0];
 if(a.status!=="Confirmed"||credits.some(c=>c.evidence!.sourceAlias===a.evidence!.sourceAlias||gap(a.event.date,c.event.date)<0||gap(a.event.date,c.event.date)>7)||credits.filter(c=>c.status!=="Failed").reduce((n,c)=>n+c.event.paise,0)>a.event.paise)return null;
 return {a,credits:credits.filter(c=>c.status==="Confirmed")};
}
export function validateSourceMatches(captures:Capture[],matches:Match[]){
 const byId=new Map(captures.map(c=>[c.event.id,c])),g=groups(captures);
 for(const m of matches.filter(m=>m.origin==="Approved source evidence")){
  const a=byId.get(m.leftId),key=a?.evidence?.transferAlias;
  if(m.kind==="Partial transfer"){const s=key?split(g.get(key)??[]):null;if(!s||s.a.event.id!==m.leftId||!s.credits.some(c=>c.event.id===m.rightId))throw Error("Conflicting split transfer evidence");continue;}
  if(m.kind==="Duplicate"){
   const cluster=key?duplicateGroup(g.get(key)??[]):null;
   if(!cluster||!cluster.some(c=>c.event.id===m.leftId)||!cluster.some(c=>c.event.id===m.rightId))throw Error("Conflicting duplicate source evidence");
   continue;
  }
  const p=key?pair(g.get(key)??[]):null;
  if(!p||p[0].event.id!==m.leftId||p[1].event.id!==m.rightId||p[2]!==m.kind)throw Error("Conflicting source evidence; undo automatic match before importing");
 }
}
export function sourceReview(l:Ledger){
 const bindings=new Map((l.walletState.sourceBindings??[]).map(b=>[b.sourceAlias,b]));
 const grouped=new Map<string,Capture[]>();
 for(const c of l.captures){const a=c.evidence?.sourceAlias;if(!a)continue;const rows=grouped.get(a)??[];rows.push(c);grouped.set(a,rows);}
 return [...grouped].map(([alias,rows])=>{
  const accountKinds=new Set(rows.flatMap(c=>walletLegs(c.event).map(([a])=>a)));
  const signerKinds=new Set(rows.map(c=>c.signer??"Unsigned"));
  const account=accountKinds.size===1&&signerKinds.size===1?[...accountKinds][0]:null;
  const binding=bindings.get(alias),walletId=binding?.walletId??null;
  const signer=signerKinds.size===1?[...signerKinds][0]:null;
  const provenance=binding&&signer!==null&&binding.signer!==undefined&&binding.signer===(signer==="Unsigned"?null:signer);
  return {alias,account,walletId,signer,provenance:!!provenance,count:rows.length,last:rows.reduce((last,c)=>c.event.date>last?c.event.date:last,""),eligible:l.walletState.wallets.filter(w=>w.account===account).map(w=>({id:w.id,label:walletSourceLabel(w)+" "+(l.walletState.wallets.filter(x=>walletSourceLabel(x)===walletSourceLabel(w)).findIndex(x=>x.id===w.id)+1)}))};
 });
}
export function approveSource(l:Ledger,sourceAlias:string,walletId:string):Ledger{
 const row=sourceReview(l).find(r=>r.alias===sourceAlias);
 if(!row||!row.eligible.some(w=>w.id===walletId)||row.walletId&&row.walletId!==walletId)throw Error("Invalid source approval; revoke old approval first");
 const other=(l.walletState.sourceBindings??[]).filter(b=>b.walletId===walletId&&b.sourceAlias!==sourceAlias);
 if(other.length){
  const signed=l.captures.filter(c=>c.evidence?.sourceAlias===sourceAlias&&c.signer&&c.status==="Confirmed"&&c.confidence==="Reported"&&c.evidence.relation==="Duplicate observation");
  const linked=signed.some(c=>l.captures.some(b=>other.some(o=>o.sourceAlias===b.evidence?.sourceAlias)&&b.status==="Confirmed"&&b.confidence==="Reported"&&b.signer===c.signer&&b.evidence?.transferAlias===c.evidence?.transferAlias&&b.evidence?.relation==="Duplicate observation"&&pair([c,b])?.[2]==="Duplicate"));
  if(!linked)throw Error("Additional source for this wallet requires signed duplicate correlation");
 }
 const sourceBindings=[...(l.walletState.sourceBindings??[]).filter(b=>b.sourceAlias!==sourceAlias),{sourceAlias,walletId,signer:row.signer==="Unsigned"?null:row.signer}];
 return reconcileSourceEvidence(validate({...l,walletState:{...l.walletState,sourceBindings}}));
}
export function approveNewSourceWallet(l:Ledger,sourceAlias:string):Ledger{
 const row=sourceReview(l).find(r=>r.alias===sourceAlias);
 if(!row||!row.account||row.walletId)throw Error("Choose an unapproved source with a known funding type");
 const id=crypto.randomUUID();
 const withWallet=validate({...l,walletState:{...l.walletState,wallets:[...l.walletState.wallets,{id,account:row.account}]}});
 return approveSource(withWallet,sourceAlias,id);
}
export function revokeSource(l:Ledger,sourceAlias:string):Ledger{
 return validate({...l,walletState:{...l.walletState,sourceBindings:(l.walletState.sourceBindings??[]).filter(b=>b.sourceAlias!==sourceAlias)}});
}
// Batch in one validated ledger write. Never overwrite existing manual allocations.
export function reconcileSourceEvidence(l:Ledger):Ledger{
 const bindings=new Map((l.walletState.sourceBindings??[]).map(b=>[b.sourceAlias,b]));
 if(!bindings.size)return l;
 const sourceKinds=new Map(sourceReview(l).map(r=>[r.alias,r.provenance?r.account:null]));
 const wallets=new Map(l.walletState.wallets.map(w=>[w.id,w])),active=new Map(activeEntries(l).map(e=>[e.id,e])),assignments=new Map(l.walletState.assignments.map(a=>[a.entryId,a]));
 const eligible=new Map<string,string>();
 for(const c of l.captures){
  if(c.status!=="Confirmed"||!c.evidence||!active.has(c.event.id))continue;
  const binding=bindings.get(c.evidence.sourceAlias),walletId=binding?.walletId,w=walletId?wallets.get(walletId):null,legs=walletLegs(c.event);
  if(!binding||binding.signer===undefined||binding.signer!==(c.signer??null))continue;
  if(!walletId||!w||sourceKinds.get(c.evidence.sourceAlias)!==w.account||legs.length!==1||legs[0][0]!==w.account)continue;
  const prior=assignments.get(c.event.id);
  if(prior&&prior.legs[0]!==null&&prior.legs[0]!==walletId)continue;
  eligible.set(c.event.id,walletId);
  if(!prior||prior.legs[0]===null)assignments.set(c.event.id,{entryId:c.event.id,legs:[walletId]});
 }
 const matches=[...l.operations.matches],corrections:Correction[]=[...l.corrections];
 // Any prior decision involving either leg prevents an automatic override.
 const reviewed=new Set(matches.flatMap(m=>[m.leftId,m.rightId]));
 for(const rows of groups(l.captures).values()){
  const cluster=duplicateGroup(rows);
  if(cluster){
   const ids=new Set(cluster.map(c=>c.event.id));
   const prior=matches.filter(m=>ids.has(m.leftId)||ids.has(m.rightId));
   // A rejected/manual decision freezes further automatic changes in the group.
   if(prior.some(m=>m.kind!=="Duplicate"||m.origin!=="Approved source evidence"||!ids.has(m.leftId)||!ids.has(m.rightId)))continue;
   const roots=new Set(prior.map(m=>m.leftId));if(roots.size>1)continue;
   const ready=cluster.filter(c=>c.confidence==="Reported"&&eligible.has(c.event.id)&&active.has(c.event.id)&&!active.get(c.event.id)?.expenseSplit&&!active.get(c.event.id)?.capitalActivity&&!l.corrections.some(x=>x.entryId===c.event.id));
   const root=roots.size?[...roots][0]:ready[0]?.event.id;
   if(!root||!ready.some(c=>c.event.id===root))continue;
   const wallet=eligible.get(root),entry=active.get(root);
   if(!wallet||!entry)continue;
   for(const c of ready){
    const id=c.event.id,e=active.get(id);
    if(id===root||reviewed.has(id)||eligible.get(id)!==wallet||!e||e.kind!==entry.kind)continue;
    matches.push({id:crypto.randomUUID(),leftId:root,rightId:id,kind:"Duplicate",origin:"Approved source evidence"});
    corrections.push({id:crypto.randomUUID(),entryId:id,date:day(),action:"Void",category:null});reviewed.add(id);reviewed.add(root);
   }
   continue;
  }
  const s=split(rows);
  if(s){
   const ai=s.a.event.id,aw=eligible.get(ai),debit=active.get(ai);
   const prior=matches.filter(m=>m.leftId===ai||m.rightId===ai);
   if(s.a.confidence!=="Reported"||!aw||!debit||!["Unclassified debit","Transfer out"].includes(debit.kind)||debit.expenseSplit||prior.some(m=>m.leftId!==ai||m.kind!=="Partial transfer"||m.origin!=="Approved source evidence"))continue;
   const candidates=s.credits.filter(c=>{const bi=c.event.id,bw=eligible.get(bi),credit=active.get(bi);return c.confidence==="Reported"&&!!bw&&bw!==aw&&credit?.kind==="Unclassified credit"&&!reviewed.has(bi)&&!l.corrections.some(x=>x.entryId===bi);});
   if(!candidates.length)continue;
   // Do not override a user correction or a manually linked partial transfer.
   if(debit.kind==="Unclassified debit"){
    if(l.corrections.some(c=>c.entryId===ai))continue;
    corrections.push({id:crypto.randomUUID(),entryId:ai,date:day(),action:"Transfer pending",category:null});
   }
   for(const c of candidates){matches.push({id:crypto.randomUUID(),leftId:ai,rightId:c.event.id,kind:"Partial transfer",origin:"Approved source evidence"});reviewed.add(c.event.id);}
   reviewed.add(ai);
   continue;
  }
  const p=pair(rows);if(!p)continue;
  const [a,b,kind]=p;
  if(a.signer&&(a.confidence!=="Reported"||b.confidence!=="Reported"))continue;
  const ai=a.event.id,bi=b.event.id,aw=eligible.get(ai),bw=eligible.get(bi),debit=active.get(ai),credit=active.get(bi);
  if(kind==="Duplicate"){
   if(!aw||aw!==bw||reviewed.has(ai)||reviewed.has(bi)||!debit||!credit||debit.kind!==credit.kind||debit.expenseSplit||credit.expenseSplit||l.corrections.some(c=>c.entryId===ai||c.entryId===bi))continue;
   matches.push({id:crypto.randomUUID(),leftId:ai,rightId:bi,kind,origin:"Approved source evidence"});
   corrections.push({id:crypto.randomUUID(),entryId:bi,date:day(),action:"Void",category:null});reviewed.add(ai);reviewed.add(bi);continue;
  }
  if(!aw||!bw||(kind==="Transfer reversal"?aw!==bw:aw===bw)||reviewed.has(ai)||reviewed.has(bi)||!debit||!credit||debit.expenseSplit||!(isDebit(debit.kind)||debit.kind==="Transfer out")||!isReceipt(credit.kind)||debit.category!=="Review"||credit.incomeCategory&&credit.incomeCategory!=="Unclassified income")continue;
  if(kind!=="Self transfer"&&(debit.kind!=="Unclassified debit"&&debit.kind!=="Transfer out"||credit.kind!=="Unclassified credit"))continue;
  // Explicit user nature/category decisions take precedence over exporter hints.
  // A locally confirmed pending transfer is still eligible for its matching receipt.
  if(l.corrections.some(c=>c.entryId===bi||c.entryId===ai&&c.action!=="Transfer pending"))continue;
  matches.push({id:crypto.randomUUID(),leftId:ai,rightId:bi,kind,origin:"Approved source evidence"});
  reviewed.add(ai);reviewed.add(bi);
 }
 return validate({...l,corrections,walletState:{...l.walletState,assignments:[...assignments.values()]},operations:{...l.operations,matches}});
}
// A rejected automatic classification stays rejected even if a file is replayed.
export function undoSourceMatch(l:Ledger,id:string):Ledger{
 const m=l.operations.matches.find(x=>x.id===id&&x.origin==="Approved source evidence");
 if(!m)throw Error("Unknown automatic match");
 if(m.kind==="Duplicate")return undoDuplicate(l,id);
 return validate({...l,operations:{...l.operations,matches:l.operations.matches.map(x=>x.id===id?{id:m.id,leftId:m.leftId,rightId:m.rightId,kind:m.kind==="Self transfer"?"Separate movements":"Rejected source match"}:x)}});
}
