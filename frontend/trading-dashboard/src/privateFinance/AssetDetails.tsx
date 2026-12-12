import {ChoiceField,ChoiceOption} from "../WorkspaceUI";
import {useState} from "react";
import AdvancedSavingsWorkspace from "./AdvancedSavingsWorkspace";
import {toPaise,type Ledger} from "./ledger";
import {effectiveGoals,linkedGoalValue,validateAssets,type Asset} from "./planning";
import {sharedGoalPlan,termSummary,validateTerms,type AssetTerms} from "./assetTerms";
import {day} from "./ledger";
import {integratedPlan} from "./integratedPlan";
const types=["Fixed deposit","Recurring deposit","Physical gold","Physical silver","Other physical metal","PPF","EPF","NPS","Bonds outside portfolio"];
const specs:Record<string,readonly [string,string][]>={
 FD:[["principal","Original deposit (₹)"],["annualBps","Yearly nominal interest (%)"],["months","Term (months)"],["frequency","Compounds per year (1, 2, 4, 12)"]],
 RD:[["monthly","Monthly deposit (₹)"],["annualBps","Yearly nominal interest (%)"],["months","Term (months)"]],
 Retirement:[["monthly","Expected monthly contribution (₹)"],["annualBps","Assumed yearly net return (%)"],["months","Projection months"]],
 Bond:[["face","Face value (₹)"],["cost","Acquisition cost (₹)"],["couponBps","Yearly coupon (%)"],["months","Remaining months"],["frequency","Coupons per year (1, 2, 4, 12)"],["redemption","Assumed redemption (₹)"],["taxBps","Assumed coupon tax (%)"]],
 Metal:[["weightMg","Weight (grams)"],["purityBps","Purity (%)"],["referencePaisePerGram","Pure metal reference price per gram (₹)"],["discountBps","Estimated resale deduction (%)"],["cost","Total purchase cost (₹)"]]
};
const zero=(v:string)=>/^0(?:\.0{1,2})?$/.test(v)?0:toPaise(v);
function fixed(v:string,places:number){if(places===0){if(!/^\d{1,9}$/.test(v))throw Error("Invalid integer");return Number(v);}if(!(new RegExp("^\\d{1,9}(\\.\\d{1,"+places+"})?$")).test(v))throw Error("Invalid number");const [a,b=""]=v.split(".");return Number(a)*10**places+Number(b.padEnd(places,"0"));}
function kindOf(a:Asset){return a.kind==="Fixed deposit"?"FD":a.kind==="Recurring deposit"?"RD":["PPF","EPF","NPS"].includes(a.kind)?"Retirement":a.kind==="Bonds outside portfolio"?"Bond":"Metal";}
function display(t:AssetTerms|null|undefined):Record<string,string>{
 if(!t)return {};
 return Object.fromEntries(Object.entries(t).filter(([k])=>k!=="type").map(([k,v])=>[k,String(Number(v)/(["annualBps","purityBps","discountBps","principal","monthly","referencePaisePerGram","cost","face","redemption","couponBps","taxBps"].includes(k)?100:k==="weightMg"?1000:1))]));
}
function withoutEvidence(a:Asset,terms:AssetTerms|null){const {valuationEvidence,...rest}=a;void valuationEvidence;return {...rest,terms};}
export default function AssetDetails({ledger,show,onChange}:{ledger:Ledger;show:(n:number)=>string;onChange:(next:Ledger)=>void}){
 const eligible=ledger.assets.filter(a=>types.includes(a.kind));
 const [selected,setSelected]=useState(""),[fields,setFields]=useState<Record<string,string>>({}),[monthly,setMonthly]=useState(""),[earmarked,setEarmarked]=useState(""),[error,setError]=useState("");
 const asset=eligible.find(a=>a.id===selected),type=asset?kindOf(asset):null;
 const [plan,setPlan]=useState<{monthly:number;earmarked:number}|null>(null);
 const derived=integratedPlan(ledger,day());
 const result=plan?sharedGoalPlan(effectiveGoals(ledger.goals,ledger.assets),day(),plan.monthly,plan.earmarked+ledger.goals.reduce((n,g)=>n+linkedGoalValue(g,ledger.assets),0)):null;
 function save(){if(!asset||!type)return;try{
  const values=Object.fromEntries(specs[type].map(([k])=>{const v=fields[k]??"";return [k,["principal","monthly","referencePaisePerGram","cost","face","redemption"].includes(k)?zero(v):["annualBps","purityBps","discountBps","couponBps","taxBps"].includes(k)?(v.startsWith("-")?-fixed(v.slice(1),2):fixed(v,2)):k==="weightMg"?fixed(v,3):fixed(v,0)];}));
  const t=validateTerms({type,...values},asset.kind);
  onChange({...ledger,assets:validateAssets(ledger.assets.map(a=>a.id===asset.id?withoutEvidence(a,t):a))});setError("");
 }catch{setError("Check terms, amounts and whole compounding periods.");}}
 return <div className="pf-columns"><section className="pf-panel"><h2>Savings & investment terms</h2>
 {eligible.filter(a=>a.terms).map(a=>{const t=termSummary(a.terms!,a.valuePaise);return <div className="pf-review" key={a.id}><span>{a.kind}<small>{t.label} · scenario only</small></span><strong>{show(t.value)}</strong><small>{t.otherLabel}: {show(t.other)}</small></div>;})}
 {!eligible.length?<small>Add a savings, bond or physical metal asset in My wealth first.</small>:<><div className="atlas-choice-wrapper"><ChoiceField label="Choose recorded asset" value={selected} onChange={choice=>{const a=eligible.find(x=>x.id===choice);setSelected(choice);setFields(display(a?.terms));setError("");}}><ChoiceOption value="">Choose asset</ChoiceOption>{eligible.map((a,i)=><ChoiceOption key={a.id} value={a.id}>{a.kind} {i+1} · {show(a.valuePaise)}</ChoiceOption>)}</ChoiceField></div>{type&&<form onSubmit={e=>{e.preventDefault();save();}}>{specs[type].map(([k,label])=><label key={k}>{label}<input required inputMode="decimal" value={fields[k]??""} onChange={e=>setFields(f=>({...f,[k]:e.target.value}))}/></label>)}<button>Save terms</button><button type="button" onClick={()=>{if(asset){onChange({...ledger,assets:ledger.assets.map(a=>a.id===asset.id?withoutEvidence(a,null):a)});setFields({});}}}>Remove terms</button></form>}</>}
 <small>FD uses the entered compounding frequency. RD assumes monthly compounding and end-month deposits. Metal quotes and resale deductions are entered by you. Retirement terms are assumed net growth from the recorded balance; bonds use entered remaining coupon periods, redemption and assumed coupon tax (not capital gains). No statutory eligibility or actual payout is inferred. Your recorded asset value is not changed.</small></section>
 <section className="pf-panel"><h2>Can I fund all my goals?</h2>{derived.monthly!==null&&<button type="button" onClick={()=>{setMonthly(String(derived.monthly!/100));setPlan(null);}}>Use recorded monthly saving capacity</button>}<form onSubmit={e=>{e.preventDefault();try{setPlan({monthly:zero(monthly),earmarked:zero(earmarked)});setError("");}catch{setError("Enter valid savings amounts.");}}}><label>Money you can save monthly (₹)<input inputMode="decimal" required value={monthly} onChange={e=>{setMonthly(e.target.value);setPlan(null);}}/></label><label>Independent cash already set aside (₹)<input inputMode="decimal" required value={earmarked} onChange={e=>{setEarmarked(e.target.value);setPlan(null);}}/></label><button>Check funding</button></form>
 {result&&<><strong>{!ledger.goals.length?"Set a goal first":result.feasible?"Entered funding covers the deadlines":"Review your goal funding"}</strong>{result.overAllocated&&<small>Existing amounts allocated to goals exceed the money entered as available.</small>}{result.expired&&<small>At least one unfunded goal has no full month remaining.</small>}<div className="pf-review"><span>Minimum shared monthly contribution</span><strong>{result.required===null?"—":show(result.required)}</strong></div><div className="pf-review"><span>Additional monthly contribution needed</span><strong>{result.monthlyGap===null?"—":show(result.monthlyGap)}</strong></div>{result.milestones.map(g=><div className="pf-review" key={g.id}><span>{g.kind} · {g.months} months</span><strong>{g.gap?show(g.gap)+" short":"Covered in scenario"}</strong></div>)}</>}
 <small>Assumes no future growth and one constant monthly contribution. Linked assets are counted at recorded values; liquidity and sale proceeds are not guaranteed.</small></section>{error&&<p role="alert">{error}</p>}<AdvancedSavingsWorkspace show={show}/></div>;
}
