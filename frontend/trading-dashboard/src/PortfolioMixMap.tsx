import {ReportDialog,ChoiceField,ChoiceOption} from "./WorkspaceUI";
import {useState} from "react";
import {buildMix,redirectSip,type MixInput,type Slice} from "./portfolioMix";

const FILLS=["#2f6f9f","#c27c0e","#4f8a5b","#8a5a9e","#b04a4a","#5b6b7a","#9a8f2e","#2a8a8a"];
const GREY="#9aa3ab";
const pct=(n:number)=>n.toFixed(1)+"%";
const inr=(n:number)=>new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",maximumFractionDigits:0}).format(n);
const fill=(s:Slice,i:number)=>s.known?FILLS[i%FILLS.length]:GREY;

export function MixBar({title,slices,colors,showPercent=true}:{title:string;slices:Slice[];colors?:string[];showPercent?:boolean}){
  const text=slices.map(s=>showPercent?`${s.label} ${pct(s.percent)}`:s.label).join(", ");
  const color=(s:Slice,i:number)=>colors?.[i]??fill(s,i);
  return <div>
    <div role="img" aria-label={`${title}: ${text}`} style={{display:"flex",height:18,borderRadius:4,overflow:"hidden",border:"1px solid #8883"}}>
      {slices.map((s,i)=><div key={s.label} style={{width:`${s.percent}%`,background:color(s,i)}}/>)}
    </div>
    <ul style={{listStyle:"none",padding:0,margin:"6px 0 0",display:"flex",flexWrap:"wrap",gap:"4px 14px"}}>
      {slices.map((s,i)=><li key={s.label}><span aria-hidden="true" style={{display:"inline-block",width:10,height:10,background:color(s,i),marginRight:5}}/>{s.label}{showPercent&&" · "+pct(s.percent)}</li>)}
    </ul>
  </div>;
}

export default function PortfolioMixMap({diversification}:{diversification:MixInput}){
  const mix=buildMix(diversification);
  const [monthly,setMonthly]=useState("");
  const [months,setMonths]=useState("12");
  const known=mix.categories.filter(c=>c.known).map(c=>c.label);
  const [from,setFrom]=useState("");
  const [to,setTo]=useState("");
  if(!mix.categories.length)return null;
  const top=mix.categories[0];
  const sentence=top.known
    ? `Your biggest area is ${top.label}, about ${pct(top.percent)} of your fund money.`
    : "We could not tell the type of these funds yet.";
  const fromValue=known.includes(from)?from:known[0]??"";
  const toValue=known.includes(to)&&to!==fromValue?to:known.find(k=>k!==fromValue)??"";
  const result=redirectSip(mix,Number(monthly),Number(months),fromValue,toValue);
  return <section className="doctor-item" aria-label="Where your fund money sits">
    <h3>Where your fund money sits</h3>
    <MixBar title="Fund money by type of fund" slices={mix.categories}/>
    <p>{sentence}</p>
    <p className="muted tiny">No target mix has been recorded, so this shows today's mix only. It does not say you hold too much or too little of anything.</p>
    {mix.categoryCoverage!=null&&mix.categoryCoverage<100&&<p role="status">We could place {pct(mix.categoryCoverage)} of your fund money into a type. The rest stays "Not classified".</p>}
    <ReportDialog title="Industries behind your money, and the numbers" retainContent>
      {mix.sectors.length>0?<>
        <MixBar title="Industries as a share of your whole portfolio" slices={mix.sectors}/>
        <p className="muted tiny">Based on fund holdings reported on {mix.sectorDate??"an unknown date"}. {mix.sectorCoverage!=null?`${pct(mix.sectorCoverage)} of your portfolio could be placed in an industry; the rest is not shown.`:""}</p>
      </>:<p>We do not have fresh, matching industry data for your funds, so no industry picture is shown.</p>}
      <div className="tablewrap"><table><thead><tr><th>Type of fund</th><th>Share of fund money</th></tr></thead><tbody>
        {mix.categories.map(c=><tr key={c.label}><td>{c.label}</td><td>{pct(c.percent)}</td></tr>)}
      </tbody></table></div>
    </ReportDialog>
    <ReportDialog title="What if I send future SIP money somewhere else?" retainContent>
      {mix.fundValue==null||known.length<2
        ?<p>We need at least two known fund types and a recorded fund value to show this.</p>
        :<>
          <div className="compact-data-form">
            <label>Monthly SIP amount (₹)<input type="number" min="1" step="1" value={monthly} onChange={e=>setMonthly(e.target.value)}/></label>
            <div className="atlas-choice-wrapper"><ChoiceField label="For how many months" value={months} onChange={choice=>setMonths(choice)}>{["6","12","24","36"].map(m=><ChoiceOption key={m} value={m}>{m}</ChoiceOption>)}</ChoiceField></div>
            <div className="atlas-choice-wrapper"><ChoiceField label="Now going to" value={fromValue} onChange={choice=>setFrom(choice)}>{known.map(k=><ChoiceOption key={k}>{k}</ChoiceOption>)}</ChoiceField></div>
            <div className="atlas-choice-wrapper"><ChoiceField label="Move it to" value={toValue} onChange={choice=>setTo(choice)}>{known.filter(k=>k!==fromValue).map(k=><ChoiceOption key={k}>{k}</ChoiceOption>)}</ChoiceField></div>
          </div>
          {result?<>
            <p>Over {result.months} months you would add {inr(result.added)}.</p>
            <h4>If it keeps going to {fromValue}</h4><MixBar title="Mix if SIP stays" slices={result.before}/>
            <h4>If it goes to {toValue}</h4><MixBar title="Mix if SIP is redirected" slices={result.after}/>
            <p className="muted tiny">Only your new money is moved. Nothing is sold, and no growth is assumed. This is a research illustration, not advice.</p>
          </>:<p className="muted tiny">Enter a monthly amount to compare.</p>}
        </>}
    </ReportDialog>
  </section>;
}
