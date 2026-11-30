import {it,expect} from "vitest";
import {emptyLedger,validate,day} from "./ledger";
import {familyPlanSummary,saveFamilyPlan,removeFamilyPlan,createFamilySnapshot,readFamilySnapshot,type FamilyPlan} from "./familyFinance";
import {sealPrivate,openPrivate,readDocumentCards,readPrivateEnvelope,type DocumentCard} from "./privateDocuments";
import {seal,openVault} from "./vault";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0"),now=day(),pass="separate-test-password";
const p:FamilyPlan={id:id(1),purpose:"Education",goalId:null,monthlyTarget:100000,ownerContribution:40000,members:[{id:id(2),role:"Adult",monthlyContribution:20000,consentOn:now}],reviewedOn:now};
it("keeps consented plans separate from actual transactions, limits exported aggregates and expires consent",()=>{
 const l=saveFamilyPlan(emptyLedger(),p);
 expect(l.entries).toEqual([]);expect(l.assets).toEqual([]);expect(familyPlanSummary(p)).toMatchObject({expected:20000,ownerGap:60000,plannedGap:40000});
 expect(validate(l)).toEqual(l);expect(()=>saveFamilyPlan(l,{...p,members:[{...p.members[0],role:"Dependent"}]})).toThrow();
 expect(()=>saveFamilyPlan(l,{...p,goalId:id(99)})).toThrow();
 expect(()=>createFamilySnapshot(p,{owner:true,expected:true,consent:false})).toThrow();
 const s=createFamilySnapshot(p,{owner:false,expected:true,consent:true});expect(s).toEqual({version:1,asOf:now,purpose:"Education",monthlyTarget:100000,ownerContribution:null,expectedContribution:20000});
 expect(()=>readFamilySnapshot({...s,memberName:"private"})).toThrow();
 expect(familyPlanSummary({...p,members:[{...p.members[0],consentOn:"2025-01-01"}]}).expected).toBe(0);
 expect(removeFamilyPlan(l,p.id).entries).toEqual(l.entries);
});
it("authenticates separate document encryption and shared aggregate envelopes; rejects raw fields and wrong domains",async()=>{
 const card:DocumentCard={id:id(3),type:"Nomination review",status:"Reviewed externally",reviewedOn:now,renewOn:null,amount:null};
 expect(()=>readDocumentCards([{...card,nominee:"private"}])).toThrow();
 const docs=await sealPrivate("documents",[card],pass);
 expect(JSON.stringify(docs)).not.toContain("Nomination review");
 expect(await openPrivate("documents",docs,pass)).toEqual([card]);
 await expect(openPrivate("documents",docs,"different-test-password")).rejects.toThrow();
 await expect(openPrivate("family-summary",{...docs,kind:"family-summary"},pass)).rejects.toThrow();
 const l=validate({...emptyLedger(),operations:{...emptyLedger().operations,documentVault:docs}});
 expect(await openVault(await seal(l,"ledger-test-password"),"ledger-test-password")).toEqual(l);
 const snap=createFamilySnapshot(p,{owner:true,expected:false,consent:true});
 const shared=await sealPrivate("family-summary",snap,pass);
 expect(await openPrivate("family-summary",shared,pass)).toEqual(snap);
 expect(()=>readPrivateEnvelope(shared,"documents")).toThrow();
},30000);

it("invalidates old consent after material household assumptions change, without treating expired contributions as a complete plan",()=>{
 const l=saveFamilyPlan(emptyLedger(),p);
 expect(()=>saveFamilyPlan(l,{...p,monthlyTarget:p.monthlyTarget+1})).toThrow();
 expect(saveFamilyPlan(l,{...p,monthlyTarget:p.monthlyTarget+1,members:[]}).operations.familyPlans![0].members).toEqual([]);
 const stale={...p,members:[{...p.members[0],consentOn:"2025-01-01"}]};
 expect(familyPlanSummary(stale).plannedGap).toBeNull();
 expect(()=>createFamilySnapshot(stale,{owner:false,expected:true,consent:true})).toThrow();
});
