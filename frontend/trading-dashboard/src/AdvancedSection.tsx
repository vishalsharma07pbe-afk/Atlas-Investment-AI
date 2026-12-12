import type {ReactNode} from "react";
import {ReportDialog} from "./WorkspaceUI";
export default function AdvancedSection({title,description,children}:{title:string;description:string;children:ReactNode}){
 return <ReportDialog title={title} buttonLabel={title}><p className="muted">{description}</p><div className="advanced-tools-content">{children}</div></ReportDialog>;
}
