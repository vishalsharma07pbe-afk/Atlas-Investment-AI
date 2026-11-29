/** Foreground-only, single-flight polling. Always stop/abort on disposal. */
export function visiblePolling(load:(signal:AbortSignal)=>Promise<void>,interval:number){
 const controller=new AbortController();
 let pending=false;
 async function run(){
  if(controller.signal.aborted||pending||document.visibilityState==="hidden")return;
  pending=true;
  try{await load(controller.signal);}catch{/* Each consumer owns its error state. */}
  finally{pending=false;}
 }
 const visibility=()=>{if(document.visibilityState==="visible")void run();};
 void run();
 const timer=window.setInterval(run,interval);
 document.addEventListener("visibilitychange",visibility);
 return ()=>{
  controller.abort();
  window.clearInterval(timer);
  document.removeEventListener("visibilitychange",visibility);
 };
}

/** Retry failed local reads quickly, then back off to normal foreground cadence.
 * No overlapping calls; never retry writes through this helper.
 */
export function recoveringPolling(load:(signal:AbortSignal)=>Promise<boolean>,interval:number,retryInterval=5000){
 const controller=new AbortController();
 let timer:number|undefined;
 let pending=false, failures=0;
 const visible=()=>document.visibilityState!=="hidden";
 const clear=()=>{if(timer!==undefined){window.clearTimeout(timer);timer=undefined;}};
 async function run(){
  if(controller.signal.aborted||pending||!visible())return;
  clear();pending=true;
  let success=false;
  try{success=await load(controller.signal);}catch{/* A failed read is retried. */}
  finally{
   pending=false;
   if(!controller.signal.aborted&&visible()){
    failures=success?0:Math.min(failures+1,8);
    timer=window.setTimeout(run,success?interval:Math.min(interval,retryInterval*2**(failures-1)));
   }
  }
 }
 const visibility=()=>{if(document.visibilityState==="hidden")clear();else void run();};
 const online=()=>{void run();};
 document.addEventListener("visibilitychange",visibility);
 window.addEventListener("online",online);
 void run();
 return ()=>{
  controller.abort();clear();
  document.removeEventListener("visibilitychange",visibility);
  window.removeEventListener("online",online);
 };
}
