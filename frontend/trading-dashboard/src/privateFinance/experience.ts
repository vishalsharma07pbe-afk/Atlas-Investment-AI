// Static feature search. No financial records or external requests.
import {workspaceTitles,type Workspace} from "./workspace";
export type PrivateTheme="system"|"light"|"dark";
export const themes=["system","light","dark"] as const;
export function readTheme(v:unknown):PrivateTheme{return themes.includes(v as PrivateTheme)?v as PrivateTheme:"system";}
export const navigationGroups=[
 {label:"Money",items:["home","pf-money","pf-capture","pf-intelligence","pf-calendar"]},
 {label:"Plan & invest",items:["pf-wealth","pf-invest","pf-protection","pf-guidance","pf-journeys"]},
 {label:"Private tools",items:["pf-family","pf-ask","pf-notifications","pf-vault"]}
] as const satisfies readonly {label:string;items:readonly Workspace[]}[];
const aliases:Record<Workspace,string>={
 home:"overview dashboard today","pf-money":"income expense spending budgets cash wallet add transaction","pf-capture":"payment import source pending dispute","pf-intelligence":"doctor health reconcile review","pf-calendar":"calendar reports dates annual","pf-wealth":"assets net worth goals retirement investment holdings","pf-invest":"allocation risk compare research","pf-protection":"loan debt insurance bills credit","pf-guidance":"tax ITR property rent buy calculators savings PPF NPS","pf-journeys":"steps checklist procedures claims nomination inheritance fraud","pf-family":"household family document vault shared expenses","pf-ask":"assistant questions local AI","pf-notifications":"reminders alerts","pf-vault":"privacy backup export restore permissions lock"
};
export function workspaceMatches(query:string):Workspace[]{
 const q=query.trim().toLowerCase().slice(0,80);if(!q)return [];
 const tokens=q.split(/\s+/);
 return navigationGroups.flatMap(g=>g.items as readonly Workspace[]).filter(k=>tokens.every(t=>(workspaceTitles[k]+" "+aliases[k]).toLowerCase().includes(t))).slice(0,8);
}
