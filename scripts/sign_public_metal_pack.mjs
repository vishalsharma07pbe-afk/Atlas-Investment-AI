// Operator-side public catalog utility. Never invoke with a private ledger.
import {readFile,writeFile} from "node:fs/promises";
import {createPrivateKey,sign} from "node:crypto";
const [input,keyPath,output]=process.argv.slice(2);
if(!input||!keyPath||!output||input===output||keyPath===output)throw Error("Usage: node scripts/sign_public_metal_pack.mjs reviewed-public.json signing-key.pem signed-public.json");
const bytes=await readFile(input);if(bytes.length>12000)throw Error("Public payload too large");
const p=JSON.parse(bytes.toString("utf8"));
if(!p||Object.keys(p).sort().join(",")!=="expiresOn,issuedOn,quotes,version"||p.version!==1||!Array.isArray(p.quotes)||p.quotes.length<1||p.quotes.length>2||p.quotes.some(q=>Object.keys(q).sort().join(",")!=="asOf,kind,paisePerPureGram,reference"||!["Physical gold","Physical silver"].includes(q.kind)||q.reference!=="Licensed metal reference"||!Number.isSafeInteger(q.paisePerPureGram)||q.paisePerPureGram<=0))throw Error("Only reviewed public metal reference fields accepted");
const key=createPrivateKey(await readFile(keyPath));if(key.asymmetricKeyType!=="ec"||key.asymmetricKeyDetails?.namedCurve!=="prime256v1")throw Error("Use an approved P-256 signing key");
const signature=sign("sha256",bytes,{key,dsaEncoding:"ieee-p1363"}).toString("base64");
await writeFile(output,JSON.stringify({payload:bytes.toString("base64"),signature}),{flag:"wx",mode:0o644});
