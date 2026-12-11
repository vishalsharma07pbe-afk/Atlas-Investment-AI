// Lets a notification open the matching held stock in Stock Coach without a second routing system.
const EVENT="atlas:open-stock";
let pending:string|null=null;
export function requestStock(symbol:string){pending=symbol.trim().toUpperCase()||null;window.dispatchEvent(new Event(EVENT));}
export function takePendingStock(){const symbol=pending;pending=null;return symbol;}
export const OPEN_STOCK_EVENT=EVENT;
