import {readFile,readdir} from "node:fs/promises";
import {join} from "node:path";
const root="dist-private",names=await readdir(root);
if(names.sort().join(",")!=="assets,private-finance.html")throw Error("Unexpected private build contents");
const html=await readFile(join(root,"private-finance.html"),"utf8");
const localAI=process.env.ATLAS_PRIVATE_AI_MODE==="1";
if(!html.includes(localAI?"connect-src 'self'":"connect-src 'none'")||!html.includes('name="atlas-private-compartment"')||!html.includes('content="isolated"'))throw Error("Missing document controls");
if(html.includes('name="atlas-private-local-ai"')!==localAI)throw Error("Unexpected local model mode");
if(!html.includes("img-src data:;"))throw Error("Private images must be data-only");
const assets=await readdir(join(root,"assets"));
if(!assets.length||assets.some(a=>!/^[-A-Za-z0-9_]+\.(js|css)$/.test(a)))throw Error("Unexpected private assets");
for(const match of html.matchAll(/(?:src|href)="([^"]+)"/g)){
 const path=match[1];if(!path.startsWith("/assets/")||!assets.includes(path.slice(8)))throw Error("Unexpected private dependency");
}
// The approved appearance artwork must not create fetchable image resources.
const bundles=await Promise.all(assets.filter(a=>a.endsWith(".js")).map(a=>readFile(join(root,"assets",a),"utf8")));
if(!bundles.some(s=>s.includes("data:image/webp;base64,")))throw Error("Missing embedded theme artwork");
console.log("Private build includes only its own entry and local code/style assets, with embedded theme artwork.");
