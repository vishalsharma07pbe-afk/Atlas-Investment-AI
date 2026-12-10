// Narrow local statement grammar; no network, storage, raw identity output or inferred cost.
export type CasTrade={isin:string;date:string;type:"BUY"|"SELL";amount:string;units:string;nav:string;balance:string};
export type CasReview={trades:CasTrade[];issues:{line:number;code:string}[];status:"REVIEWABLE"|"WITHHELD"};
const months=["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
function dateOf(text:string){
 const m=/^(\d{2})-([A-Za-z]{3})-(\d{4})$/.exec(text);
 if(!m)return null;
 const month=months.indexOf(m[2]);if(month<0)return null;
 const iso=m[3]+"-"+String(month+1).padStart(2,"0")+"-"+m[1];
 const d=new Date(iso+"T00:00:00Z");return Number.isFinite(d.getTime())&&d.toISOString().slice(0,10)===iso?iso:null;
}
function number(text:string){
 if(!/^(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3})(?:\.\d{1,6})?$/.test(text))return null;
 const plain=text.replace(/,/g,"");
 const [whole,decimal=""]=plain.split(".");
 if(whole.length>12)return null;
 const scaled=BigInt(whole)*1000000n+BigInt(decimal.padEnd(6,"0"));
 return {plain,scaled};
}
export function parseCasText(text:string,today:string):CasReview{
 const issues:CasReview["issues"]=[],trades:CasTrade[]=[];
 const fail=(line:number,code:string)=>issues.push({line,code});
 if(text.length>500000||!/\bConsolidated Account Statement\b/i.test(text))return {trades:[],issues:[{line:0,code:"STATEMENT_FORMAT_OR_SIZE"}],status:"WITHHELD"};
 let isin:string|null=null,folio=0;
 const folios=new Map<string,number>(),seen=new Set<string>(),balances=new Map<string,bigint>(),dates=new Map<string,string>();
 const lines=text.split(/\r?\n/);
 for(let i=0;i<lines.length;i++){
  const line=lines[i].trim();if(!line)continue;
  if(/^Folio No\s*:/i.test(line)){folio++;isin=null;}
  const identity=/\bISIN\s*:\s*(INF[A-Z0-9]{9})\b/.exec(line);
  if(identity){
   if(!folio){fail(i+1,"MISSING_FOLIO_CONTEXT");continue;}
   isin=identity[1];const previous=folios.get(isin);
   if(previous!==undefined&&previous!==folio)fail(i+1,"MULTIPLE_FOLIOS_FOR_ISIN");
   folios.set(isin,folio);
  }else if(/\bISIN\s*:/i.test(line)){isin=null;fail(i+1,"UNSUPPORTED_ISIN_LAYOUT");}
  const dated=/^(\d{2}-[A-Za-z]{3}-\d{4})\s+(.+)$/.exec(line);
  if(!dated)continue;
  const date=dateOf(dated[1]);if(!date||date>today||date<"1970-01-01"||!isin){fail(i+1,"INVALID_DATE_OR_IDENTITY");continue;}
  const fields=dated[2].split(/\s+/);const tail=fields.slice(-4);const description=fields.slice(0,-4).join(" ");
  const buy=/^(?:Purchase|Systematic Investment|Sys\. Investment|SIP)(?:\b|$)/i.test(description);
  const sell=/^Redemption(?:\b|$)/i.test(description);
  if((!buy&&!sell)||tail.length!==4||/\b(switch|transfer|stamp duty|tax|fee|dividend|reinvestment|reversal|creation)\b/i.test(description)){fail(i+1,"UNSUPPORTED_TRANSACTION");continue;}
  const unwrap=(v:string)=>sell&&/^\([^()]+\)$/.test(v)?v.slice(1,-1):buy&&!/[()]/.test(v)?v:null;
  const amountText=unwrap(tail[0]),unitsText=unwrap(tail[1]);
  const amount=amountText===null?null:number(amountText),units=unitsText===null?null:number(unitsText),nav=number(tail[2]),balance=number(tail[3]);
  if(!amount||!units||!nav||!balance||amount.scaled<=0n||units.scaled<=0n||nav.scaled<=0n){fail(i+1,"INVALID_NUMERIC_FIELDS");continue;}
  const diff=amount.scaled*1000000n-units.scaled*nav.scaled;
  if(diff>10000000000n||diff< -10000000000n){fail(i+1,"AMOUNT_UNITS_NAV_MISMATCH");continue;}
  const type=buy?"BUY":"SELL",key=[isin,date,type,amount.scaled,units.scaled,nav.scaled].join("|");
  if(seen.has(key)){fail(i+1,"AMBIGUOUS_DUPLICATE");continue;}seen.add(key);
  const opening=balances.get(isin)??0n;
  const closing=opening+(buy?units.scaled:-units.scaled);
  if(closing<0n||closing!==balance.scaled||(dates.get(isin)??"")>date){fail(i+1,"INCOMPLETE_OR_UNRECONCILED_UNIT_HISTORY");continue;}
  balances.set(isin,closing);dates.set(isin,date);
  trades.push({isin,date,type,amount:amount.plain,units:units.plain,nav:nav.plain,balance:balance.plain});
 }
 if(!trades.length)fail(0,"NO_SUPPORTED_TRANSACTIONS");
 if(trades.length>2000)fail(0,"ROW_LIMIT");
 return {trades:issues.length?[]:trades,issues,status:issues.length?"WITHHELD":"REVIEWABLE"};
}
