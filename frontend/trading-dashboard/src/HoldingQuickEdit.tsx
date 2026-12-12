import {useState} from "react";
import {ReportDialog,financialTone} from "./WorkspaceUI";
import type {HoldingDraft} from "./HoldingEditor";

type Editable={symbol:string;asset_type:string;quantity:number;average_cost:number;last_price:number|null;notes?:string|null;scheme_name?:string|null};
const inr=(v:number|null)=>v==null||!Number.isFinite(v)?"—":new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",maximumFractionDigits:2}).format(v);

/** Correct a saved holding: only units and average price are typed; invested amount, value and P&L follow automatically. */
export default function HoldingQuickEdit({holding,onSave}:{holding:Editable;onSave:(draft:HoldingDraft)=>Promise<void>}){
  const fund=holding.asset_type==="MUTUAL_FUND";
  const [open,setOpen]=useState(false),[quantity,setQuantity]=useState(String(holding.quantity)),[cost,setCost]=useState(String(holding.average_cost));
  const [price,setPrice]=useState(holding.last_price==null?"":String(holding.last_price)),[busy,setBusy]=useState(false),[error,setError]=useState("");
  const q=Number(quantity),c=Number(cost),p=price===""?null:Number(price);
  const valid=q>0&&Number.isFinite(q)&&c>=0&&Number.isFinite(c)&&(p===null||p>=0);
  const invested=valid?q*c:null,value=valid&&p!==null?q*p:null,pnl=invested!==null&&value!==null?value-invested:null;
  async function save(event:React.FormEvent){event.preventDefault();if(!valid)return;setBusy(true);setError("");
    try{await onSave({symbol:holding.symbol,assetType:holding.asset_type,quantity:q,averageCost:c,lastPrice:p,notes:holding.scheme_name??holding.notes??null});setOpen(false);}
    catch{setError("The change could not be saved. Your entries were kept.");}finally{setBusy(false);}}
  return <ReportDialog title={`Edit ${fund?(holding.scheme_name||holding.notes||"fund"):holding.symbol}`} buttonLabel="Edit" open={open} onOpenChange={next=>{setOpen(next);if(next){setQuantity(String(holding.quantity));setCost(String(holding.average_cost));setPrice(holding.last_price==null?"":String(holding.last_price));setError("");}}}>
    <form className="holding-editor" onSubmit={save}>
      <label><span>{fund?"Units held":"Quantity"}</span><input aria-label="Quantity" type="number" min="0.000001" step="any" required value={quantity} onChange={e=>setQuantity(e.target.value)}/></label>
      <label><span>{fund?"Average buy NAV":"Average buy price"}</span><input aria-label="Average cost" type="number" min="0" step="any" required value={cost} onChange={e=>setCost(e.target.value)}/></label>
      <label><span>{fund?"Latest NAV (automatic)":"Current price"}</span><input aria-label="Current price" type="number" min="0" step="any" value={price} readOnly={fund} onChange={e=>setPrice(e.target.value)}/>{!fund&&<small className="muted tiny">Replaced by the live or closing price automatically when a market price is available.</small>}</label>
      <div className="holding-preview" aria-label="Automatic holding calculations"><div><span>Invested amount</span><strong>{inr(invested)}</strong></div><div><span>Current value</span><strong>{inr(value)}</strong></div><div><span>Gain / loss</span><strong className={financialTone(pnl)}>{inr(pnl)}</strong></div></div>
      {error&&<p role="alert" className="holding-notice">{error}</p>}
      <button className="primary holding-save" disabled={busy||!valid}>{busy?"Saving…":"Save changes"}</button>
    </form>
  </ReportDialog>;
}
