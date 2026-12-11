/** Session-only numbers for the What if panel. Nothing here touches storage, cookies, the console or the address bar.
 * The values are held in React state, sent once in a request body, and dropped with the page. */
export type FundFact={scheme_code:string;name:string;category:string|null;tag:string;held_ok:boolean;sip_monthly:string|null;sip_confirmed:boolean;weight_percent:number|null};
export type FundMovesSummary={version:string;stamp_duty_percent:string;funds:FundFact[];last_moves:{rung:number;scheme_code:string;shown_on:string}[];rung_7:{status:string;reason:string}};
export type Rung={rung:number;label:string;state:"CURRENT"|"NOT_NOW"|"NEEDS_YOUR_NUMBERS"|"OFF";reason?:string};
export type SessionMove={rung:number;cell:string;kind:string;scheme_code:string;fund_name:string;headline:string;amount:string;review_on:string;costs:string[];do_nothing:string;
 what_would_change_our_view:string[];numbers:string[];sources:{name:string;date:string}[];from_category?:string;to_category?:string;to_scheme_code?:string;to_fund_name?:string;sip:string};
export type SessionAnswer={version:string;stored:false;cells:{rung:number;cell:string;state:"APPLIES"|"DOES_NOT_APPLY"|"DISABLED";text:string}[];moves:SessionMove[];
 also_noticed:{rung:number;scheme_code:string;text:string}[];suppressed_existing:string[];cap_note:string;ladder:Rung[];notice:string};
export type Mandate={cash:number;reserve:number;cashDate:string;validThrough:string;consent:boolean};
export type Form={investable:string;expenses:string;emergency:string;goalAmount:string;goalDate:string;setAside:string;returnPct:string;needAmount:string;needDate:string;lump:string;lumpDate:string;mix:Record<string,string>};
export const EMPTY:Form={investable:"",expenses:"",emergency:"",goalAmount:"",goalDate:"",setAside:"",returnPct:"",needAmount:"",needDate:"",lump:"",lumpDate:"",mix:{}};
export const ENDPOINT="/intelligence/api/v1/intelligence/mutual-funds/coach-session";
export const MANDATE_ENDPOINT="/api/v1/portfolio/capital-plan";
const LABEL=/^[A-Za-z0-9 &()'.,/-]{1,200}$/;

/** A blank box is "not entered" (sent as null). Anything else must be a plain non-negative number or the form is refused. */
export function num(text:string, decimalPlaces:4|6=4):string|null|"BAD"{
 const t=text.trim();
 if(t==="")return null;
 const pattern=decimalPlaces===6?/^[0-9]{1,12}(\.[0-9]{1,6})?$/:/^[0-9]{1,12}(\.[0-9]{1,4})?$/;
 return pattern.test(t)?t:"BAD";
}
export function dateOrNull(text:string):string|null|"BAD"{
 const t=text.trim();
 return t===""?null:/^\d{4}-\d{2}-\d{2}$/.test(t)?t:"BAD";
}
export function buildRequest(form:Form,summary:FundMovesSummary,categories:{label:string;weight_percent:number}[],mandate:Mandate|null):{body:object}|{error:string}{
 const nums:[string,string][]=[["monthly_investable",form.investable],["monthly_expenses",form.expenses],["emergency_savings",form.emergency],["goal_target_amount",form.goalAmount],["goal_set_aside",form.setAside],
  ["assumed_return_pct",form.returnPct],["cash_need_amount",form.needAmount],["lump_sum",form.lump]];
 const inputs:Record<string,unknown>={};
 for(const [k,v] of nums){const n=num(v);if(n==="BAD")return {error:"Please type plain numbers only, such as 25000."};inputs[k]=n;}
 for(const [k,v] of [["goal_date",form.goalDate],["cash_need_date",form.needDate],["lump_needed_date",form.lumpDate]] as const){
  const d=dateOrNull(v);if(d==="BAD")return {error:"Please pick dates from the date box."};inputs[k]=d;}
 const mix:Record<string,string>={};
 for(const [label,v] of Object.entries(form.mix)){const n=num(v);if(n==="BAD")return {error:"Please type plain numbers only, such as 25000."};if(n!==null)mix[label]=n;}
 inputs.target_mix=Object.keys(mix).length?mix:null;
 const funds=summary.funds.map(f=>({...f,category:f.category&&LABEL.test(f.category)?f.category:null}));
 const body={inputs,funds,category_weights:categories.filter(c=>LABEL.test(c.label)&&Number.isFinite(c.weight_percent)&&c.weight_percent>=0&&c.weight_percent<=100)
   .map(c=>({label:c.label,weight_percent:String(c.weight_percent)})),
  mandate:mandate&&mandate.consent?{cash:String(mandate.cash),reserve:String(mandate.reserve),cash_date:mandate.cashDate,valid_through:mandate.validThrough,consent:true}:null,
  stamp_duty_percent:summary.stamp_duty_percent,existing_moves:summary.last_moves.map(m=>({scheme_code:m.scheme_code,rung:m.rung}))};
 return {body};
}
