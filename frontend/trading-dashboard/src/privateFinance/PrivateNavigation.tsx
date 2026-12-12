import {ChoiceField,ChoiceOption} from "../WorkspaceUI";
import {useState,useEffect} from "react";
import {themeLabel} from "../atlasThemes";
import {navigationGroups,workspaceMatches,themes,type PrivateTheme} from "./experience";
import {workspaceTitles,type Workspace} from "./workspace";
export function ThemeControl({theme,onTheme}:{theme:PrivateTheme;onTheme:(t:PrivateTheme)=>void}){
 return <div className="atlas-choice-wrapper"><ChoiceField label="Appearance" value={theme} onChange={choice=>onTheme(choice as PrivateTheme)}>{themes.map(t=><ChoiceOption key={t} value={t}>{themeLabel(t)}</ChoiceOption>)}</ChoiceField></div>;
}
export default function PrivateNavigation({workspace,onOpen}:{workspace:Workspace;onOpen:(id:string)=>void}){
 const [query,setQuery]=useState(""),[expanded,setExpanded]=useState(false);
 useEffect(()=>{setQuery("");setExpanded(false);},[workspace]);
 const matches=workspaceMatches(query);
 function go(k:Workspace){setQuery("");setExpanded(false);onOpen(k);}
 return <nav className="pf-navigation" aria-label="Private workspaces">
 <div className="pf-navigation-row"><button type="button" className="pf-nav-toggle" aria-controls="pf-nav-groups" aria-expanded={expanded} onClick={()=>setExpanded(v=>!v)}>{expanded?"Close navigation":"Browse workspaces"}</button><form className="pf-local-search" role="search" onSubmit={e=>{e.preventDefault();if(matches.length===1)go(matches[0]);}}><label><span className="pf-sr-only">Find a workspace</span><input type="search" placeholder="Find a workspace" maxLength={80} autoComplete="off" value={query} onChange={e=>setQuery(e.target.value)} onKeyDown={e=>{if(e.key==="Escape"){setQuery("");e.stopPropagation();}}}/></label>{query&&<button type="button" className="pf-secondary" onClick={()=>setQuery("")}>Clear</button>}</form></div>
 {query.trim()&&<div className="pf-search-results" aria-live="polite">{matches.length?matches.map(k=><button key={k} type="button" onClick={()=>go(k)}>{workspaceTitles[k]}</button>):<small>No matching workspace. Search is local and only matches feature names.</small>}</div>}
 <div className="pf-nav-groups" id="pf-nav-groups" hidden={!expanded}>{navigationGroups.map(group=><div key={group.label}><small>{group.label}</small><div className="pf-nav-links">{group.items.map(k=><button type="button" key={k} aria-current={workspace===k?"page":undefined} onClick={()=>go(k)}>{workspaceTitles[k]}</button>)}</div></div>)}</div>
 </nav>;
}
