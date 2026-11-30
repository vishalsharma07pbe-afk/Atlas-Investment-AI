import {day,type Ledger} from "./ledger";
import {verifySignedPublicPayload,configuredPublicKey} from "./publicPack";
import {suitabilityReview} from "./advancedPlanning";
const categories=["LARGE_CAP","MID_CAP","FLEXI_CAP","LARGE_MID_CAP","MULTI_CAP","INDEX"];
const risks=["LOW","LOW_TO_MODERATE","MODERATE","MODERATELY_HIGH","HIGH","VERY_HIGH"];
type Fund={code:string;name:string;category:string;list:"top_performers"|"growth_outlook";rank:number;score:number;risk:string;navOn:string};
type Pack={version:1;kind:"QUALIFIED_PUBLIC_RESEARCH";methodology:"MF-RESEARCH-1.1.0";issuedOn:string;expiresOn:string;horizonMonths:60;riskTolerance:"MODERATE";stockStatus:"WITHHELD_FINAL_VALIDATION";funds:Fund[]};
export type QualifiedPack=Pack&{hash:string};
const exact=(v:unknown,keys:string[])=>!!v&&typeof v==="object"&&!Array.isArray(v)&&Object.keys(v).sort().join(",")===keys.sort().join(",");
const validDay=(s:string)=>typeof s==="string"&&/^20\d\d-\d\d-\d\d$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
export function parseQualifiedResearch(v:unknown,now:string):Pack{
 if(!exact(v,["version","kind","methodology","issuedOn","expiresOn","horizonMonths","riskTolerance","stockStatus","funds"]))throw Error("Unexpected research fields");
 const p=v as Pack;
 if(p.version!==1||p.kind!=="QUALIFIED_PUBLIC_RESEARCH"||p.methodology!=="MF-RESEARCH-1.1.0"||p.issuedOn!==now||p.expiresOn!==now||!validDay(now)||p.horizonMonths!==60||p.riskTolerance!=="MODERATE"||p.stockStatus!=="WITHHELD_FINAL_VALIDATION"||!Array.isArray(p.funds)||p.funds.length>30)throw Error("Research pack expired or unsupported");
 const seen=new Set<string>(),ranks=new Set<string>(),identities=new Map<string,string>();
 for(const f of p.funds){
  if(!exact(f,["code","name","category","list","rank","score","risk","navOn"])||typeof f.code!=="string"||! /^[1-9][0-9]{0,8}$/.test(f.code)||typeof f.name!=="string"||!f.name.trim()||f.name.length>180||/[\x00-\x1f]/.test(f.name)||!categories.includes(f.category)||!["top_performers","growth_outlook"].includes(f.list)||!Number.isInteger(f.rank)||f.rank<1||f.rank>5||typeof f.score!=="number"||!Number.isFinite(f.score)||f.score<0||f.score>100||!risks.includes(f.risk)||!validDay(f.navOn)||f.navOn>now||Date.parse(now)-Date.parse(f.navOn)>7*86400000||seen.has(f.code+":"+f.list))throw Error("Invalid qualified fund");
  const rank=f.category+"/"+f.list+"/"+f.rank,identity=[f.name,f.category,f.risk,f.navOn].join("/");
  if(ranks.has(rank)||identities.has(f.code)&&identities.get(f.code)!==identity)throw Error("Conflicting qualified research identities or ranks");
  ranks.add(rank);identities.set(f.code,identity);seen.add(f.code+":"+f.list);
 }
 return p;
}
export async function verifyQualifiedResearch(raw:string,key:string|undefined=configuredPublicKey,now=day()):Promise<QualifiedPack>{
 const {payload,hash}=await verifySignedPublicPayload(raw,key);
 return {...parseQualifiedResearch(payload,now),hash};
}
export function screenQualifiedResearch(pack:QualifiedPack,l:Ledger,now:string,input:Parameters<typeof suitabilityReview>[2]){
 const {hash,...payload}=pack;
 if(!/^[a-f0-9]{64}$/.test(hash))throw Error("Unverified research");
 const p=parseQualifiedResearch(payload,now),review=suitabilityReview(l,now,input);
 if(review.available===null||review.reasons.length||input.months<60||input.risk==="Capital protection"||input.maxLoss<=0)return {budget:0,funds:[] as Fund[]};
 // Maximum total exposure under an explicit total-loss scenario, not a prediction.
 const budget=Math.min(review.available,input.maxLoss);
 const funds=budget>0?p.funds.filter(f=>risks.indexOf(f.risk)<=(input.risk==="Balanced"?2:5)):[];
 return {budget:funds.length?budget:0,funds};
}
