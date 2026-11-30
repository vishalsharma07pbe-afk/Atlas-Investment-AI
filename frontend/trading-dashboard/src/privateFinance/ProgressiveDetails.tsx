import {useState,type ReactNode} from "react";
export default function ProgressiveDetails({title,children}:{title:string;children:ReactNode}){
 const [visited,setVisited]=useState(false);
 return <details onToggle={e=>{if(e.currentTarget.open)setVisited(true);}}><summary>{title}</summary>{visited&&children}</details>;
}
