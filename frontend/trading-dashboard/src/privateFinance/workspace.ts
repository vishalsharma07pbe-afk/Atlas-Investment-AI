export const workspaceTitles={"home":"Your financial life","pf-money":"Money in & out","pf-capture":"Payment sources","pf-intelligence":"Financial Doctor","pf-wealth":"My wealth & goals","pf-protection":"Loans & protection","pf-invest":"Invest smarter","pf-guidance":"Plan my money","pf-vault":"Privacy & files","pf-ask":"Ask ATLAS","pf-calendar":"Calendar & reports","pf-notifications":"Notifications"} as const;
export type Workspace=keyof typeof workspaceTitles;
export function isWorkspace(id:string):id is Workspace{return Object.prototype.hasOwnProperty.call(workspaceTitles,id);}
