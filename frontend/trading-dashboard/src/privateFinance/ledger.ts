// Private finance domain: no network, free-text identities or provider credentials.
export const categories=["Food","Groceries","Home","Travel","Shopping","Health","Education","Bills","Other","Review"] as const;
export const kinds=["Expense","Income","Refund","Cash withdrawal","Cash deposit","Opening cash","Opening online","Investment","Debt payment"] as const;
export const methods=["Cash","UPI","Card","Bank"] as const;
export type Category=typeof categories[number];
export type Kind=typeof kinds[number];
export type Method=typeof methods[number];
export type Entry={id:string;date:string;paise:number;kind:Kind;method:Method;category:Category};
export type Budget={month:string;category:Category;paise:number};
export type Ledger={version:1;entries:Entry[];budgets:Budget[]};
export const emptyLedger=():Ledger=>({version:1,entries:[],budgets:[]});
const MAX=100000000000;
const UUID=/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const isObject=(v:unknown):v is Record<string,unknown>=>!!v&&typeof v==="object"&&!Array.isArray(v);
function exact(v:unknown,keys:string[]):Record<string,unknown>{
 if(!isObject(v)||Object.keys(v).length!==keys.length||keys.some(k=>!Object.prototype.hasOwnProperty.call(v,k)))throw Error("Unexpected fields");
 return v;
}
export function day(now=new Date()):string{
 const p=new Intl.DateTimeFormat("en-CA",{timeZone:"Asia/Kolkata",year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(now);
 const part=(type:string)=>p.find(x=>x.type===type)?.value;
 return [part("year"),part("month"),part("day")].join("-");
}
function validDate(v:unknown):v is string{
 if(typeof v!=="string"||!/^20\d\d-\d\d-\d\d$/.test(v))return false;
 const d=new Date(v+"T00:00:00Z");
 return Number.isFinite(d.valueOf())&&d.toISOString().slice(0,10)===v&&v<=day();
}
function money(v:unknown):v is number{return typeof v==="number"&&Number.isSafeInteger(v)&&v>0&&v<=MAX;}
function oneOf<T extends string>(v:unknown,options:readonly T[]):v is T{return typeof v==="string"&&options.includes(v as T);}
export function toPaise(value:string):number{
 if(!/^\d{1,9}(\.\d{1,2})?$/.test(value))throw Error("Enter an amount with up to two decimal places");
 const [whole,fraction=""]=value.split(".");
 const p=Number(whole)*100+Number(fraction.padEnd(2,"0"));
 if(!money(p))throw Error("Amount outside supported range");
 return p;
}
export const rupees=(p:number)=>new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",maximumFractionDigits:2}).format(p/100);
export function entry(value:unknown):Entry{
 const e=exact(value,["id","date","paise","kind","method","category"]);
 if(typeof e.id!=="string"||!UUID.test(e.id)||!validDate(e.date)||!money(e.paise)||!oneOf(e.kind,kinds)||!oneOf(e.method,methods)||!oneOf(e.category,categories))throw Error("Invalid sanitized payment");
 if(!["Expense","Refund"].includes(e.kind)&&e.category!=="Review")throw Error("Category applies only to spending or refunds");
 if(["Cash withdrawal","Cash deposit","Opening cash","Opening online"].includes(e.kind)&&e.method!=="Cash")throw Error("Use the cash movement type");
 return {id:e.id,date:e.date,paise:e.paise,kind:e.kind,method:e.method,category:e.category};
}
export function validate(value:unknown):Ledger{
 const l=exact(value,["version","entries","budgets"]);
 if(l.version!==1||!Array.isArray(l.entries)||l.entries.length>10000||!Array.isArray(l.budgets)||l.budgets.length>1000)throw Error("Unsupported ledger");
 const entries=l.entries.map(entry);
 if(new Set(entries.map(e=>e.id)).size!==entries.length)throw Error("Duplicate payment ID");
 if(["Opening cash","Opening online"].some(k=>entries.filter(e=>e.kind===k).length>1))throw Error("Only one opening amount per wallet");
 const budgets=l.budgets.map(raw=>{
  const b=exact(raw,["month","category","paise"]);
  if(typeof b.month!=="string"||!/^20\d\d-(0[1-9]|1[0-2])$/.test(b.month)||!oneOf(b.category,categories)||b.category==="Review"||!money(b.paise))throw Error("Invalid budget");
  return {month:b.month,category:b.category,paise:b.paise};
 });
 if(new Set(budgets.map(b=>b.month+"/"+b.category)).size!==budgets.length)throw Error("Duplicate budget");
 return {version:1,entries,budgets};
}
export function addEntries(l:Ledger,items:unknown[]):Ledger{
 if(items.length>1000)throw Error("Import limit exceeded");
 const byId=new Map(l.entries.map(e=>[e.id,e]));
 for(const raw of items){
  const e=entry(raw),prior=byId.get(e.id);
  if(prior&&JSON.stringify(prior)!==JSON.stringify(e))throw Error("Payment ID conflict");
  byId.set(e.id,e);
 }
 return validate({...l,entries:[...byId.values()]});
}
// Each record maps to equal and opposite entries. Opening balances and transfers
// do not affect income or spending. Investment outflow is not a market valuation.
export function postings(e:Entry):[string,number][]{
 const p=e.paise, wallet=e.method==="Cash"?"cash":"online";
 switch(e.kind){
 case "Opening cash":return [["cash",p],["opening",-p]];
 case "Opening online":return [["online",p],["opening",-p]];
 case "Cash withdrawal":return [["online",-p],["cash",p]];
 case "Cash deposit":return [["cash",-p],["online",p]];
 case "Income":return [[wallet,p],["income",-p]];
 case "Refund":return [[wallet,p],["expense:"+e.category,-p]];
 case "Expense":return [[wallet,-p],["expense:"+e.category,p]];
 case "Investment":return [[wallet,-p],["investment",p]];
 case "Debt payment":return [[wallet,-p],["debt-payment",p]];
 }
}
export function summarize(l:Ledger,month:string){
 const balances={cash:0,online:0};
 const spending:Record<Category,number>=Object.fromEntries(categories.map(c=>[c,0])) as Record<Category,number>;
 let income=0,invested=0,debt=0,review=0;
 for(const e of l.entries){
  for(const [account,p] of postings(e)){if(account==="cash"||account==="online")balances[account]+=p;}
  if(!e.date.startsWith(month+"-"))continue;
  if(e.kind==="Income")income+=e.paise;
  if(e.kind==="Expense"||e.kind==="Refund"){spending[e.category]+=(e.kind==="Expense"?1:-1)*e.paise;if(e.category==="Review")review++;}
  if(e.kind==="Investment")invested+=e.paise;
  if(e.kind==="Debt payment")debt+=e.paise;
 }
 const expenses=Object.values(spending).reduce((a,b)=>a+b,0);
 return {balances,spending,income,expenses,invested,debt,review,surplus:income-expenses-invested-debt,
  budgets:l.budgets.filter(b=>b.month===month).map(b=>({...b,spent:spending[b.category],status:spending[b.category]>b.paise?"Over limit":spending[b.category]>=b.paise*.9?"Near limit":"On track"}))};
}
