// Synthetic-only speech preview. Never use a recognition service unless the
// browser explicitly supports and reports installed on-device recognition.
// No audio capture files, recordings, network API, transcript persistence or cloud fallback.
export type VoiceState="idle"|"checking"|"listening"|"speaking"|"unavailable";
type RecognitionResult={results:ArrayLike<ArrayLike<{transcript:string}>>};
export interface LocalRecognition {
 processLocally:boolean;lang:string;continuous:boolean;interimResults:boolean;maxAlternatives:number;
 onresult:((e:RecognitionResult)=>void)|null;onerror:(()=>void)|null;onend:(()=>void)|null;
 start():void;abort():void;
}
export interface LocalRecognitionClass {
 new():LocalRecognition;
 available?(options:{langs:string[];processLocally:true}):Promise<string>;
}
type SpeechHost={SpeechRecognition?:LocalRecognitionClass;webkitSpeechRecognition?:LocalRecognitionClass};
export function recognitionClass(host:SpeechHost):LocalRecognitionClass|null{
 const ctor=host.SpeechRecognition??host.webkitSpeechRecognition;
 return ctor&&typeof ctor.available==="function"?ctor:null;
}
export async function prepareLocalRecognition(ctor:LocalRecognitionClass,lang:string):Promise<LocalRecognition|null>{
 if(!["en-IN","en-US","en-GB"].includes(lang)||typeof ctor.available!=="function")return null;
 try{
  const instance=new ctor();
  if(!("processLocally" in instance))return null;
  instance.processLocally=true;
  if(instance.processLocally!==true)return null;
  if(await ctor.available({langs:[lang],processLocally:true})!=="available")return null;
  instance.lang=lang;instance.continuous=false;instance.interimResults=false;instance.maxAlternatives=1;
  return instance;
 }catch{return null;}
}
export function safeTranscript(raw:unknown):string|null{
 if(typeof raw!=="string"||!raw.trim()||raw.length>180||/[@<>]|https?:|[0-9]{7,}|[\r\n]/i.test(raw))return null;
 return raw.trim();
}
export function localVoice<T extends {localService:boolean;lang:string}>(voices:readonly T[],lang:string):T|null{
 const local=voices.filter(v=>v.localService===true);
 return local.find(v=>v.lang.toLowerCase()===lang.toLowerCase())??local.find(v=>v.lang.toLowerCase().startsWith("en"))??null;
}
export function speakableAnswer(answers:readonly {title:string;rows:readonly {label:string;amount?:number;text?:string}[];note:string}[],show:(n:number)=>string):string{
 // Spoken summaries use the exact same deterministic answer, including caveats.
 return answers.map(a=>[a.title,...a.rows.slice(0,3).map(row=>row.label+": "+(row.amount!==undefined?show(row.amount):row.text??"Needs review")),a.rows.length>3?"More details are on screen.":"",a.note].filter(Boolean).join(". ")).join(". ");
}
