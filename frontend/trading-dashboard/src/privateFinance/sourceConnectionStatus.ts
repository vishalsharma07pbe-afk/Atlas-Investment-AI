const mail=["not-configured","authorizing","authorized","scan-verified","publication-pending","paused","attention","awaiting-scan"] as const;
const sms=["not-configured","receiver-ready","publication-pending","paused","attention"] as const;
type Mail=typeof mail[number];type Sms=typeof sms[number];
export type ConnectionStatus={version:1;gmail:Mail;outlook:Mail;sms:Sms};
export function checkedConnectionStatus(value:unknown):ConnectionStatus{
 if(!value||typeof value!=="object"||Array.isArray(value)||Object.keys(value).sort().join(",")!=="gmail,outlook,sms,version")throw Error("Invalid local status");
 const v=value as ConnectionStatus;if(v.version!==1||!mail.includes(v.gmail)||!mail.includes(v.outlook)||!sms.includes(v.sms))throw Error("Unknown local status");return v;
}
export function statusLabel(status:Mail|Sms):string{
 return {"not-configured":"Setup required",authorizing:"Awaiting consent",authorized:"Authorized · scan pending","scan-verified":"Test scan verified","publication-pending":"Publication pending",paused:"Paused",attention:"Needs attention","awaiting-scan":"Awaiting verified scan","receiver-ready":"Receiver ready · phone unverified"}[status];
}
