import {checkedRoute} from "./privateFinance/localModel";
import {day} from "./privateFinance/ledger";
import type {FinanceStep} from "./financePlan";
const WORDS=new Set("a about across afford after all also am amount analyze and are as at average balance before bills breakdown budget budgets can capital card cards cash check compare contribution contributions could credit current debt debts did do does each emergency essential expense expenses financial finances fixed for fund funds future get give goal goals had have health help how i in income invest investing investment investments is it last latest loan loans long me month monthly months money much my need net next now of on or other out overview paid payments plan planning portfolio protection received rent reserve review risk salary save saving savings short should show sip sips spend spending spent stock stocks tax taxes tell than the then this time to total upcoming want was wealth were what when where which will with would year years you your food groceries home travel shopping education transport fitness entertainment subscriptions insurance fees gifts donations personal care family support professional pets utilities".split(" "));
export function safePlannerWords(raw:string):string|null{
 if(typeof raw!=="string"||raw.length>180||!raw.trim()||/[^A-Za-z ?!.,]/.test(raw))return null;
 const words=raw.trim().toLowerCase().replace(/[?!.,]/g," ").replace(/\s+/g," ").trim();
 return words&&words.split(" ").every(w=>WORDS.has(w))?words:null;
}
export function checkedModelPlan(value:unknown,now=day()):FinanceStep[]{
 if(!value||typeof value!=="object"||Object.keys(value).join(",")!=="routes")throw Error("Invalid model plan");
 const routes=(value as {routes:unknown}).routes;
 if(!Array.isArray(routes)||routes.length>4)throw Error("Invalid model plan");
 const queries=routes.map(q=>checkedRoute(q,now));
 if(queries.some(q=>q===null))throw Error("Invalid model route");
 const unique=queries.filter((q,i)=>queries.findIndex(p=>JSON.stringify(p)===JSON.stringify(q))===i);
 return unique.length?[{kind:"tool",request:{kind:"tools",queries:unique.filter(q=>q!==null)}}]:[];
}
export async function modelEnabled(signal:AbortSignal):Promise<boolean>{
 const r=await fetch("/api/v1/finance/plan",{signal,credentials:"same-origin",cache:"no-store",redirect:"error"});
 if(!r.ok)return false;
 const v=await r.json();return v&&Object.keys(v).join(",")==="enabled"&&v.enabled===true;
}
export async function modelFinancePlan(raw:string,signal:AbortSignal):Promise<FinanceStep[]>{
 const words=safePlannerWords(raw);if(!words)throw Error("Unsupported planner wording");
 const r=await fetch("/api/v1/finance/plan",{method:"POST",credentials:"same-origin",cache:"no-store",redirect:"error",signal,headers:{"Content-Type":"application/json"},body:JSON.stringify({words})});
 if(!r.ok)throw Error("Isolated planner unavailable");
 return checkedModelPlan(await r.json());
}
