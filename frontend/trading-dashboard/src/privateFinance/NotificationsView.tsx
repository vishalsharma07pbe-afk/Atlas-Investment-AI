import {ReportDialog} from "../WorkspaceUI";
import {useEffect,useMemo,useRef,useState} from "react";
import {validate,type Ledger} from "./ledger";
import {acknowledgeAlerts,unreadFromAlerts,type LocalAlert} from "./notifications";
export default function Notifications({ledger,onChange,onOpen,visible,paused,today,alerts}:{ledger:Ledger;onChange:(l:Ledger)=>void;onOpen:(id:string)=>void;visible:boolean;paused:boolean;today:string;alerts:LocalAlert[]}){
 const [includeRead,setIncludeRead]=useState(false),[limit,setLimit]=useState(30),[native,setNative]=useState(false),[permissionStatus,setPermissionStatus]=useState("Off");
 const sent=useRef(new Set<string>());
 const unread=useMemo(()=>unreadFromAlerts(ledger,alerts),[ledger,alerts]),rows=includeRead?alerts:unread,unreadKeys=new Set(unread.map(a=>a.key));
 useEffect(()=>{
  if(!native||paused||typeof Notification==="undefined"||Notification.permission!=="granted")return;
  const newRows=unread.filter(a=>a.priority===1&&!sent.current.has(a.key+"/"+a.revision));
  if(!newRows.length)return;
  try{new Notification("ATLAS",{body:"Open your private workspace to review updates.",tag:"atlas-private-review"});for(const a of newRows)sent.current.add(a.key+"/"+a.revision);}
  catch{setNative(false);setPermissionStatus("Device notifications unavailable");}
 },[native,paused,unread]);
 async function enable(){try{if(typeof Notification==="undefined")throw Error();const p=await Notification.requestPermission();setNative(p==="granted");setPermissionStatus(p==="granted"?"On for this session":"Permission not granted");}catch{setNative(false);setPermissionStatus("Not supported");}}
 function acknowledge(keys:string[]){onChange(validate({...ledger,notificationReviews:acknowledgeAlerts(ledger,today,keys)}));}
 if(!visible)return null;
 return <section className="pf-panel"><h2>Notifications</h2><div className="pf-review"><span>Needs review</span><strong>{unread.length===500?"500+":unread.length}</strong></div><div className="pf-actions"><button type="button" disabled={!unread.length} onClick={()=>acknowledge(unread.map(a=>a.key))}>Mark all as read</button><button type="button" aria-pressed={includeRead} onClick={()=>{setIncludeRead(x=>!x);setLimit(30);}}>{includeRead?"Unread only":"Show read"}</button></div>
 {rows.slice(0,limit).map(a=><div className="pf-review" key={a.key}><span><strong>{a.label}</strong><small>{a.detail}{!unreadKeys.has(a.key)?" · Read":""}</small></span><button type="button" onClick={()=>onOpen(a.target)}>Open</button>{unreadKeys.has(a.key)&&<button type="button" onClick={()=>acknowledge([a.key])}>Read</button>}</div>)}{!rows.length&&<small>No new notifications from recorded data.</small>}{rows.length>limit&&<button type="button" onClick={()=>setLimit(n=>n+30)}>Show more · {Math.min(limit,rows.length)}/{rows.length}</button>}
 <small>Read does not resolve the underlying issue. New material changes appear again; the inbox is limited to 500 active items.</small>
 <ReportDialog title="Device reminders" retainContent><div className="pf-review"><span>Generic device notification</span><strong>{permissionStatus}</strong></div>{native?<button type="button" onClick={()=>{setNative(false);setPermissionStatus("Off");}}>Turn off for this session</button>:<button type="button" onClick={()=>void enable()}>Allow generic reminders</button>}<small>Optional, while this vault is unlocked and supported by your browser. Device notification contains no amounts, names, counts or financial issue details. Not a closed-app scheduler. OS notification permission can also be revoked in browser settings.</small></ReportDialog>
 </section>;
}
