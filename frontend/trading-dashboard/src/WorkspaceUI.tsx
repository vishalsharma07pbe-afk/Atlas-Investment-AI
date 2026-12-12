import {Children,isValidElement,useEffect,useId,useRef,useState,type ReactNode} from "react";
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
// Search inputs can consume Escape in WebKit before the dialog's native cancel
// event. Handle it at capture time, but only for the last opened report.
// A stack also prevents Escape from closing both an editor and its child picker.
const reportStack:HTMLDialogElement[]=[];
function topReport(){return reportStack[reportStack.length-1];}
let lockCount=0,oldOverflow="";
function lockPage(){if(lockCount++===0){oldOverflow=document.body.style.overflow;document.body.style.overflow="hidden";}return()=>{if(--lockCount===0)document.body.style.overflow=oldOverflow;};}
export function ReportDialog({title,children,className="",buttonLabel,open:controlledOpen,openRequest,onOpenChange,retainContent=false,id:triggerId,disabled=false,focusSearch=false,inline=false}:{
 title:ReactNode;children:ReactNode;className?:string;buttonLabel?:ReactNode;openRequest?:object|string;
 open?:boolean;onOpenChange?:(open:boolean)=>void;retainContent?:boolean;id?:string;disabled?:boolean;focusSearch?:boolean;inline?:boolean;
}){
 const [localOpen,setOpen]=useState(false);
 const open=controlledOpen??localOpen;
 const dialog=useRef<HTMLDialogElement>(null),trigger=useRef<HTMLButtonElement>(null),id=useId();
 const onChange=useRef(onOpenChange);
 onChange.current=onOpenChange;
 function change(next:boolean){
  setOpen(next);
  onChange.current?.(next);
 }
 useEffect(()=>{
  if(openRequest!==undefined){setOpen(true);onChange.current?.(true);}
 },[openRequest]);
 useEffect(()=>{
  if(!open)return;
  const el=dialog.current;
  if(!el)return;
  const release=lockPage();
  if(typeof el.showModal==="function")el.showModal();
  else el.setAttribute("open","");
  reportStack.push(el);
  if(focusSearch)el.querySelector<HTMLInputElement>('input[type="search"]')?.focus();
  const opener=trigger.current;
  const escape=(event:KeyboardEvent)=>{
   if(event.key!=="Escape"||event.isComposing||event.repeat||topReport()!==el)return;
   // Do not intercept Escape from an unrelated native dialog.
   const target=event.target instanceof Element?event.target.closest("dialog[open]"):null;
   if(target&&target!==el)return;
   event.preventDefault();
   event.stopImmediatePropagation();
   setOpen(false);
   onChange.current?.(false);
  };
  document.addEventListener("keydown",escape,true);
  return()=>{
   document.removeEventListener("keydown",escape,true);
   const index=reportStack.lastIndexOf(el);
   const wasTop=index===reportStack.length-1;
   if(index>=0)reportStack.splice(index,1);
   if(el.open&&typeof el.close==="function")el.close();
   else el.removeAttribute("open");
   release();
   if(wasTop&&opener?.isConnected)opener.focus({preventScroll:true});
  };
 },[open,focusSearch]);
 if(inline)return <section className={"atlas-report-inline "+className} aria-labelledby={id}><h3 id={id}>{title}</h3>{children}</section>;
 return <div className={"atlas-report-entry "+className}>
  <button ref={trigger} id={triggerId} type="button" className="atlas-report-trigger" aria-haspopup="dialog" aria-expanded={open} disabled={disabled} onClick={()=>change(true)}>{buttonLabel??title}</button>
  {(open||retainContent)&&<dialog ref={dialog} className="atlas-report-dialog" aria-labelledby={id} aria-modal="true"
   onCancel={event=>{if(event.target===event.currentTarget){event.preventDefault();if(topReport()===event.currentTarget)change(false);}}}
   onClick={event=>{if(event.target===event.currentTarget||(event.target instanceof Element&&event.target.closest("[data-atlas-close-report]")?.closest("dialog")===event.currentTarget))change(false);}}>
   <div className="atlas-report-frame">{open&&<header className="atlas-report-header"><h2 id={id}>{title}</h2><button type="button" className="atlas-report-close" aria-label="Close report" onClick={()=>change(false)}>×</button></header>}<div className="atlas-report-body">{children}</div></div>
  </dialog>}
 </div>;
}
export function FinancialChange({value,suffix="%",digits=1}:{value:number|null|undefined;suffix?:string;digits?:number}){
 return <strong className={value!=null&&value>0?"atlas-gain":value!=null&&value<0?"atlas-loss":""}>{value==null||!Number.isFinite(value)?"—":(value>0?"+":"")+value.toFixed(digits)+suffix}</strong>;
}
export function financialTone(value:number|null|undefined){
 return typeof value==="number"&&Number.isFinite(value)&&value!==0?value>0?"positive":"negative":"";
}

export function CatalogSearchDialog({title,inputLabel,value,onChange,placeholder,selection,results,pending=false,footer}:{
 title:string;inputLabel:string;value:string;onChange:(value:string)=>void;placeholder:string;selection?:string;
 results:ReactNode[];pending?:boolean;footer?:ReactNode;
}){
 return <ReportDialog title={title} buttonLabel={selection?<>{title}<strong>{selection}</strong></>:title} className="atlas-catalog-search" focusSearch>
  <input type="search" autoComplete="off" aria-label={inputLabel} value={value} onFocus={event=>event.currentTarget.select()} onChange={event=>onChange(event.target.value)}
   placeholder={placeholder} onKeyDown={event=>{if(event.key==="Enter")event.preventDefault();}}/>
  <div className="atlas-choice-list atlas-catalog-results" aria-label="Search results">
   {results.length?results:<p role="status">{pending?"Searching…":value.trim()&&!selection?"No matching results.":"Enter a name, symbol or code to search."}</p>}
  </div>
  {footer}
 </ReportDialog>;
}

/** Small choice sets stay on screen. Large sets open a searchable list in a
 * dialog, never an inline accordion or native dropdown. Selection is explicit
 * and controlled by the caller; no browser storage or network is used. */
type Choice={id:string;label:string;disabled?:boolean};
export function WorkspaceChoicePicker({label,options,value,onChange,placeholder="Choose",forceDialog=false,disabled=false,id}:{
 label:string;options:Choice[];value:string;onChange:(id:string)=>void;placeholder?:string;forceDialog?:boolean;disabled?:boolean;id?:string;
}){
 const [query,setQuery]=useState("");
 const selected=options.find(o=>o.id===value);
 if(!forceDialog&&options.length<=4)return <div id={id} className="atlas-workspace-filters" role="group" aria-label={label}>
  {options.map(o=><button type="button" key={o.id} value={o.id} aria-pressed={value===o.id} disabled={disabled||o.disabled} onClick={()=>onChange(o.id)}>{o.label}</button>)}
 </div>;
 const results=options.filter(o=>o.label.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()));
 return <ReportDialog title={label} buttonLabel={label+": "+(selected?.label??placeholder)} className="atlas-choice-picker" id={id} disabled={disabled} focusSearch onOpenChange={open=>{if(!open)setQuery("");}}>
  <input type="search" aria-label={"Search "+label.toLocaleLowerCase()} value={query} onChange={e=>setQuery(e.target.value)} placeholder="Search options" onKeyDown={e=>{if(e.key==="Enter")e.preventDefault();}}/>
  <div role="group" aria-label={label+" options"} className="atlas-choice-list">
   {results.map(o=><button key={o.id} type="button" value={o.id} disabled={o.disabled} aria-pressed={o.id===value} data-atlas-close-report onClick={()=>onChange(o.id)}>{o.label}</button>)}
   {!results.length&&<p>No matching options.</p>}
  </div>
 </ReportDialog>;
}

type ChoiceOptionProps={value?:string|number;disabled?:boolean;children:ReactNode};
/** Choice descriptions let mapped records keep their existing identity and display text. */
export function ChoiceOption(_props:ChoiceOptionProps){return null;}
function choiceText(node:ReactNode){
 return Children.toArray(node).filter(part=>typeof part==="string"||typeof part==="number").join("").replace(/\s+/g," ").trim();
}
export function ChoiceField({label,value,onChange,children,required=false,disabled=false,id,showLabel=true}:{
 label:string;value:string|number;onChange:(value:string)=>void;children:ReactNode;required?:boolean;disabled?:boolean;id?:string;showLabel?:boolean;
}){
 const field=useRef<HTMLDivElement>(null);
 const [invalid,setInvalid]=useState(false);
 const options=Children.toArray(children).flatMap(option=>{
  if(!isValidElement<ChoiceOptionProps>(option)||option.type!==ChoiceOption)return [];
  const {value,children,disabled}=option.props;
  const label=choiceText(children);
  return [{id:String(value??label),label,disabled}];
 });
 const chosen=options.find(option=>option.id===String(value)&&!option.disabled);
 return <div ref={field} className="atlas-choice-field">
  {showLabel&&options.length<=4&&<span className="atlas-choice-label">{label}</span>}
  <WorkspaceChoicePicker id={id} label={label} options={options} value={chosen?.id??""} disabled={disabled} onChange={next=>{setInvalid(false);onChange(next);}}/>
  {required&&<input className="atlas-choice-validation" tabIndex={-1} aria-hidden="true" disabled={disabled} required value={chosen?.id??""}
   onChange={()=>{}} onInvalid={event=>{event.preventDefault();setInvalid(true);field.current?.querySelector<HTMLButtonElement>("button:not(:disabled)")?.focus();}}/>}
  {invalid&&!chosen?.id&&!disabled&&<span role="alert">Choose an option for {label.toLocaleLowerCase()}.</span>}
 </div>;
}
