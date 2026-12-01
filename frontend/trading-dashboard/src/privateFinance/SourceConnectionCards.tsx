import {useState} from "react";
const sources=[
 {id:"gmail",name:"Gmail",mark:"M",color:"#d94d42",note:"Approved payment emails",steps:["Register a desktop OAuth client with Google.","Choose a dedicated Gmail label and approved payment templates.","Authorize the test account using the local enrollment helper."]},
 {id:"outlook",name:"Outlook",mark:"O",color:"#3287df",note:"Approved payment emails",steps:["Register a desktop OAuth client with Microsoft.","Choose a dedicated Outlook folder and approved payment templates.","Authorize the test account using the local enrollment helper."]},
 {id:"ios",name:"iPhone SMS",mark:"●",color:"#28af72",note:"Selected messages via Shortcuts",steps:["Build and sign the iOS preview companion in Xcode.","Pair it to the local ATLAS SMS receiver.","Create a selected-sender Message automation in Apple Shortcuts. Historical inbox access is unavailable."]},
 {id:"android",name:"Android SMS",mark:"▤",color:"#389c78",note:"Approved sender templates",steps:["Install the Android test companion on a permitted test device.","Pair it with the local SMS receiver.","Allow SMS permission if supported; enable scheduled collection."]}
] as const;
export default function SourceConnectionCards({locked=false}:{locked?:boolean}){
 const [selected,setSelected]=useState<string|null>(null);
 const current=sources.find(s=>s.id===selected);
 return <section className="pf-source-overview" aria-label="Payment connection setup"><h2>Payment sources</h2><small>Connect approved test sources. Provider authorization and device verification are not yet production-enabled.</small><div className="pf-source-grid">{sources.map(s=><button className="pf-source-card" key={s.id} type="button" aria-pressed={selected===s.id} onClick={()=>setSelected(s.id)}><span className="pf-source-mark" style={{background:s.color}} aria-hidden="true">{s.mark}</span><span><strong>{s.name}</strong><small>{s.note}</small><small>Setup required</small></span><span aria-hidden="true">›</span></button>)}</div>
 {current&&<section className="pf-panel pf-source-steps"><h3>{current.name} setup</h3><ol>{current.steps.map(step=><li key={step}>{step}</li>)}</ol><small>{locked?"Unlock your encrypted workspace before registering the local inbox.":"Register the encrypted inbox below before authorizing the local collector. These steps describe the engineering preview, not a completed connection."}</small><button type="button" className="pf-secondary" onClick={()=>setSelected(null)}>Close setup guide</button></section>}
 </section>;
}
