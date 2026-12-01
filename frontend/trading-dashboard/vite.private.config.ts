import {defineConfig} from "vite";
import react from "@vitejs/plugin-react";
const localAI=process.env.ATLAS_PRIVATE_AI_MODE==="1";
export default defineConfig({
 plugins:[react(),{name:"private-preview-marker",transformIndexHtml(html){
  return {html:localAI?html.replace("connect-src 'none'","connect-src 'self'"):html,tags:[{tag:"meta",attrs:{name:"atlas-private-compartment",content:"isolated"},injectTo:"head"},...(localAI?[{tag:"meta",attrs:{name:"atlas-private-local-ai",content:"enabled"},injectTo:"head" as const}]:[])]};
 }}],
 publicDir:false,
 build:{outDir:"dist-private",emptyOutDir:true,sourcemap:false,
  // The isolated browser and native static servers intentionally serve JS/CSS
  // only. Bundle reviewed, bounded raster artwork as data: images (already
  // permitted by CSP). Never expand the static server or network allowlist.
  assetsInlineLimit(filePath,content){
   const name=filePath.replace(/\\/g,"/");
   if(!/\/src\/reference-art\/(dark|light|lavender|peach|orbit|electric|emerald|indigo|gold|coral|sunset|jade|magenta|aurora)-(hero|ribbon|reference)\.webp$/.test(name))return undefined;
   if(content.length<16||content.length>128*1024||content.toString("ascii",0,4)!=="RIFF"||content.toString("ascii",8,12)!=="WEBP"||content.readUInt32LE(4)+8!==content.length)throw Error("Invalid bundled reference artwork");
   return true;
  },rollupOptions:{input:"private-finance.html"}},
});
