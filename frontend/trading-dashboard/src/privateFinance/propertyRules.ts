// Exact-scope state fee schedule interface. No statutory rates are bundled.
// The reviewer must attest the official inputs, applicability and rounding.
// Unsupported tiers, concessions, local surcharges or ambiguous basis must be
// assessed externally; never select a nearby jurisdiction or estimate a rate.
import {day,type Ledger} from "./ledger";
import {configuredReviewerKey,evidenceGate,ruleBundleVersion} from "./knowledgeGate";
import {configuredPublicKey,verifySignedPublicPayload} from "./publicPack";
import {jurisdictions,propertyTypes,type PropertyCase} from "./propertyIntelligence";
const MAX=100000000000;
const configuredSchedule=import.meta.env.VITE_ATLAS_PROPERTY_RULE_PACK as string|undefined;
export const defaultPropertySchedule=configuredSchedule;
function record(v:unknown,keys:string[]):Record<string,unknown>{if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!==[...keys].sort().join(","))throw Error("Invalid property rule format");return v as Record<string,unknown>;}
function integer(v:unknown,min=0,max=MAX){if(typeof v!=="number"||!Number.isSafeInteger(v)||v<min||v>max)throw Error("Invalid property rule value");return v;}
function date(v:unknown):string{if(typeof v!=="string"||!/^20\d\d-\d\d-\d\d$/.test(v)||!Number.isFinite(Date.parse(v))||new Date(v+"T00:00:00Z").toISOString().slice(0,10)!==v)throw Error("Invalid schedule date");return v;}
function one<T extends string>(v:unknown,values:readonly T[]):T{if(typeof v!=="string"||!values.includes(v as T))throw Error("Invalid rule jurisdiction");return v as T;}
type Formula={bps:number;fixed:number;minimum:number;maximum:number|null;rounding:"Nearest paise"|"Up to rupee"|"Nearest rupee"};
function formula(v:unknown):Formula{
 const x=record(v,["bps","fixed","minimum","maximum","rounding"]),minimum=integer(x.minimum),maximum=x.maximum===null?null:integer(x.maximum,minimum);
 return {bps:integer(x.bps,0,10000),fixed:integer(x.fixed),minimum,maximum,rounding:one(x.rounding,["Nearest paise","Up to rupee","Nearest rupee"] as const)};
}
function evaluate(f:Formula,basis:number){
 const numerator=BigInt(basis)*BigInt(f.bps)+BigInt(f.fixed)*10000n;
 const rounded=f.rounding==="Nearest paise"?(numerator+5000n)/10000n:f.rounding==="Up to rupee"?(numerator+999999n)/1000000n*100n:(numerator+500000n)/1000000n*100n;
 return integer(Math.min(f.maximum??Number.MAX_SAFE_INTEGER,Math.max(f.minimum,Number(rounded))));
}
export async function assessStatePropertyFees(l:Ledger,c:PropertyCase,input:{basis:number;confirmed:boolean},serialized=defaultPropertySchedule,now=day(),reviewerKey=configuredReviewerKey,publisherKey=configuredPublicKey){
 if(!serialized||!reviewerKey||!publisherKey||reviewerKey===publisherKey||!input.confirmed)throw Error("Independent reviewed schedule and applicability confirmation required");
 // Compare actual key bytes too, rejecting alternate encodings of the same key.
 if(atob(reviewerKey)===atob(publisherKey))throw Error("Reviewer must be independent of publisher");
 const {payload,hash}=await verifySignedPublicPayload(serialized,reviewerKey);
 const p=record(payload,["version","kind","bundle","indexHash","reviewedOn","expiresOn","rules"]);
 const state=l.operations.evidenceState;
 if(!state||p.version!==1||p.kind!=="Reviewed property fee schedule"||p.bundle!==ruleBundleVersion||p.indexHash!==state.hash||!evidenceGate(l,["propertyRegistration","propertyValuation"],now).allowed)throw Error("Property schedule requires matching official evidence");
 const reviewed=date(p.reviewedOn),expires=date(p.expiresOn);
 if(reviewed<state.retrievedOn||reviewed>now||expires<now||expires<reviewed||Date.parse(expires)-Date.parse(reviewed)>31*86400000||!Array.isArray(p.rules)||p.rules.length<1||p.rules.length>60)throw Error("Expired or unsupported schedule");
 const rules=p.rules.map(raw=>{
  const x=record(raw,["jurisdiction","type","from","through","minBasis","maxBasis","duty","registration"]);
  const from=date(x.from),through=date(x.through),minBasis=integer(x.minBasis,1),maxBasis=integer(x.maxBasis,minBasis);
  if(from>through)throw Error("Invalid effective dates");
  return {jurisdiction:one(x.jurisdiction,jurisdictions),type:one(x.type,propertyTypes),from,through,minBasis,maxBasis,duty:formula(x.duty),registration:formula(x.registration)};
 });
 const basis=integer(input.basis,1),matched=rules.filter(r=>r.jurisdiction===c.jurisdiction&&r.type===c.type&&r.from<=now&&r.through>=now&&basis>=r.minBasis&&basis<=r.maxBasis);
 if(matched.length!==1)throw Error("No unique reviewed property rule matches");
 const rule=matched[0];return {duty:evaluate(rule.duty,basis),registration:evaluate(rule.registration,basis),hash,reviewedOn:reviewed,expiresOn:expires,basis};
}
