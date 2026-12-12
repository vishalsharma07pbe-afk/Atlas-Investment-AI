import {useEffect,useId,useRef,useState,type ReactNode} from "react";
import "./workspace-ui.css";

type Option={id:string;label:ReactNode;disabled?:boolean};
export function WorkspaceFilters({label,options,value,onChange}:{label:string;options:Option[];value:string;onChange:(id:string)=>void}){
 return <div className="atlas-workspace-filters" role="group" aria-label={label}>{options.map(o=><button type="button" key={o.id} aria-pressed={value===o.id} disabled={o.disabled} onClick={()=>onChange(o.id)}>{o.label}</button>)}</div>;
}
export function WorkspaceSections({label,sections,initial,value,onChange}:{label:string;sections:(Option&{content:ReactNode})[];initial?:string;value?:string;onChange?:(id:string)=>void}){
 const [selected,setSelected]=useState(initial??sections[0]?.id??"");
 const active=sections.find(s=>s.id===(value??selected))??sections[0];
 if(!active)return null;
 return <div className="atlas-workspace"><WorkspaceFilters label={label} options={sections} value={active.id} onChange={id=>{setSelected(id);onChange?.(id);}}/><div className="atlas-workspace-content" key={active.id} aria-label={typeof active.label==="string"?active.label+" content":undefined}>{active.content}</div></div>;
}
let lockCount=0,oldOverflow="";
function lockPage(){if(lockCount++===0){oldOverflow=document.body.style.overflow;document.body.style.overflow="hidden";}return()=>{if(--lockCount===0)document.body.style.overflow=oldOverflow;};}
export function ReportDialog({title,children,className="",buttonLabel,openRequest}:{title:ReactNode;children:ReactNode;className?:string;buttonLabel?:ReactNode;openRequest?:object|string}){
 const [open,setOpen]=useState(false),dialog=useRef<HTMLDialogElement>(null),trigger=useRef<HTMLButtonElement>(null),id=useId();
 useEffect(()=>{if(openRequest!==undefined)setOpen(true);},[openRequest]);
 useEffect(()=>{if(!open)return;const el=dialog.current;if(!el)return;const release=lockPage();if(typeof el.showModal==="function")el.showModal();else el.setAttribute("open","");
 return()=>{if(el.open&&typeof el.close==="function")el.close();release();trigger.current?.focus();};},[open]);
 return <div className={"atlas-report-entry "+className}><button ref={trigger} type="button" className="atlas-report-trigger" aria-haspopup="dialog" onClick={()=>setOpen(true)}>{buttonLabel??title}</button>{open&&<dialog ref={dialog} className="atlas-report-dialog" aria-labelledby={id} aria-modal="true" onCancel={e=>{e.preventDefault();setOpen(false);}} onClick={e=>{if(e.target===e.currentTarget||(e.target instanceof Element&&e.target.closest("[data-atlas-close-report]")?.closest("dialog")===e.currentTarget))setOpen(false);}}><div className="atlas-report-frame"><header className="atlas-report-header"><h2 id={id}>{title}</h2><button type="button" className="atlas-report-close" aria-label="Close report" onClick={()=>setOpen(false)}>×</button></header><div className="atlas-report-body">{children}</div></div></dialog>}</div>;
}
export function FinancialChange({value,suffix="%",digits=1}:{value:number|null|undefined;suffix?:string;digits?:number}){
 return <strong className={value!=null&&value>0?"atlas-gain":value!=null&&value<0?"atlas-loss":""}>{value==null||!Number.isFinite(value)?"—":(value>0?"+":"")+value.toFixed(digits)+suffix}</strong>;
}

/** Small choice sets stay on screen. Large sets open a searchable list in a
 * dialog, never an inline accordion or native dropdown. Selection is explicit
 * and controlled by the caller; no browser storage or network is used. */
export function WorkspaceChoicePicker({label,options,value,onChange,placeholder="Choose",forceDialog=false}:{label:string;options:{id:string;label:string;disabled?:boolean}[];value:string;onChange:(id:string)=>void;placeholder?:string;forceDialog?:boolean}){
 const [query,setQuery]=useState("");
 const selected=options.find(o=>o.id===value);
 if(!forceDialog&&options.length<=4)return <WorkspaceFilters label={label} options={options} value={value} onChange={onChange}/>;
 const results=options.filter(o=>o.label.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()));
 return <ReportDialog title={label} buttonLabel={label+": "+(selected?.label??placeholder)} className="atlas-choice-picker">
  {options.length>8&&<input type="search" aria-label={"Search "+label.toLocaleLowerCase()} value={query} onChange={e=>setQuery(e.target.value)} placeholder="Search options"/>}
  <div role="group" aria-label={label+" options"} className="atlas-choice-list">
   {results.map(o=><button key={o.id} type="button" disabled={o.disabled} aria-pressed={o.id===value} data-atlas-close-report onClick={()=>{onChange(o.id);setQuery("");}}>{o.label}</button>)}
   {!results.length&&<p>No matching options.</p>}
  </div>
 </ReportDialog>;
}
