import {validatePortfolioPacket,validatePortfolioObservation} from "../portfolioSnapshot";
import {validate,type Ledger} from "./ledger";
export function applyPortfolioSnapshot(l:Ledger,raw:unknown,id:()=>string=()=>crypto.randomUUID(),now=new Date()){
 const p=validatePortfolioPacket(raw,now),old=l.assets.find(a=>a.kind==="Existing stocks & funds (total)");
 if(old&&old.valuedOn>p.valued_on)throw Error("Older portfolio valuation");
 if(old&&old.valuedOn===p.valued_on&&old.valuePaise===p.paise)return l;
 if(old?.portfolioObservedAt&&old.valuedOn===p.valued_on)throw Error("Disconnect automatic sync and update a newer valuation date");
 const asset={id:old?.id??id(),kind:"Existing stocks & funds (total)" as const,valuePaise:p.paise,valuedOn:p.valued_on,maturityOn:null};
 return validate({...l,assets:[...l.assets.filter(a=>a.kind!==asset.kind),asset]});
}

export function applyPortfolioObservation(l:Ledger,raw:unknown,id:()=>string=()=>crypto.randomUUID(),now=new Date()){
 const p=validatePortfolioObservation(raw,now),old=l.assets.find(a=>a.kind==="Existing stocks & funds (total)");
 if(!p.valuation)return {ledger:l,status:"Unavailable · last recorded value retained"};
 const v=p.valuation;
 if(old&&(old.valuedOn>v.valued_on||old.portfolioObservedAt&&old.portfolioObservedAt>p.observed_at))throw Error("Older portfolio observation");
 if(old?.portfolioObservedAt===p.observed_at){if(old.valuePaise!==v.paise||old.valuedOn!==v.valued_on)throw Error("Conflicting portfolio observation");return {ledger:l,status:"Source checked · value unchanged"};}
 const asset={id:old?.id??id(),kind:"Existing stocks & funds (total)" as const,valuePaise:v.paise,valuedOn:v.valued_on,maturityOn:null,portfolioObservedAt:p.observed_at};
 return {ledger:validate({...l,assets:[...l.assets.filter(a=>a.kind!==asset.kind),asset]}),status:"Recorded value synchronized · "+v.valued_on};
}
