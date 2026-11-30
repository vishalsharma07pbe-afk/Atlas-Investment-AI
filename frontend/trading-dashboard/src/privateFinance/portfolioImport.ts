import {validatePortfolioPacket} from "../portfolioSnapshot";
import {validate,type Ledger} from "./ledger";
export function applyPortfolioSnapshot(l:Ledger,raw:unknown,id:()=>string=()=>crypto.randomUUID(),now=new Date()){
 const p=validatePortfolioPacket(raw,now),old=l.assets.find(a=>a.kind==="Existing stocks & funds (total)");
 if(old&&old.valuedOn>p.valued_on)throw Error("Older portfolio valuation");
 if(old&&old.valuedOn===p.valued_on&&old.valuePaise===p.paise)return l;
 const asset={id:old?.id??id(),kind:"Existing stocks & funds (total)" as const,valuePaise:p.paise,valuedOn:p.valued_on,maturityOn:null};
 return validate({...l,assets:[...l.assets.filter(a=>a.kind!==asset.kind),asset]});
}
