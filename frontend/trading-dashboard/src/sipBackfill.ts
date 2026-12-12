export type SipRequest={schemeCode:number;schemeName:string;monthlyAmount:number;startDate:string;nextInstallmentDate?:string;adjustments?:{dueDate:string;amount?:number;skip?:boolean}[]};
type History={status:string;installments?:number;units?:number;average_cost?:number;invested?:number};
const inr=(v:number)=>new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",maximumFractionDigits:2}).format(v);

/** Saves a SIP and lets the backend calculate every past installment at that date's official NAV. */
export async function saveSipWithHistory(draft:SipRequest,confirmReplace:(message:string)=>boolean=message=>window.confirm(message)):Promise<string>{
  const post=async(replaceExisting:boolean)=>{
    const response=await fetch("/api/v1/research-workspace/sip-plans",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({...draft,nextInstallmentDate:draft.nextInstallmentDate??draft.startDate,active:true,backfill:true,replaceExisting})});
    if(!response.ok)throw Error((await response.json().catch(()=>null))?.message||"SIP could not be saved");
    return await response.json() as {history?:History};
  };
  let history=(await post(false)).history;
  if(history?.status==="HOLDING_KEPT"&&history.units!=null&&history.invested!=null&&
     confirmReplace(`You already have units saved for this fund. Your SIP since ${draft.startDate} works out to ${history.units} units (${history.installments} installments, ${inr(history.invested)} invested, average NAV ${inr(history.average_cost??0)}). Replace your saved units with this calculation?`))
    history=(await post(true)).history;
  if(history?.status==="BUILT")return `SIP saved. ${history.installments} installments were calculated at official NAVs: ${history.units} units, ${inr(history.invested??0)} invested, average NAV ${inr(history.average_cost??0)}.`;
  if(history?.status==="HOLDING_KEPT")return "SIP saved. Your existing units were kept; future installments will be added automatically.";
  if(history?.status==="NO_NAV")return "SIP saved. Official NAVs for the start date are not available yet, so units will be added automatically once published.";
  return "SIP saved. Future installments will be added automatically.";
}
