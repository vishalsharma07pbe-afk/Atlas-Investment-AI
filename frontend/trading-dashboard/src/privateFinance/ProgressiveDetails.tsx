import {useState,type ReactNode} from "react";
import {ReportDialog} from "../WorkspaceUI";

export default function ProgressiveDetails({title,children}:{title:string;children:ReactNode}){
 const [visited,setVisited]=useState(false);
 return <ReportDialog title={title} retainContent={visited} onOpenChange={open=>{if(open)setVisited(true);}}>{children}</ReportDialog>;
}
