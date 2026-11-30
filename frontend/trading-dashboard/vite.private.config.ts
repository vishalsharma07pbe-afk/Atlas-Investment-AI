import {defineConfig} from "vite";
import react from "@vitejs/plugin-react";
const localAI=process.env.ATLAS_PRIVATE_AI_MODE==="1";
export default defineConfig({
 plugins:[react(),{name:"private-preview-marker",transformIndexHtml(html){
  return {html:localAI?html.replace("connect-src 'none'","connect-src 'self'"):html,tags:[{tag:"meta",attrs:{name:"atlas-private-compartment",content:"isolated"},injectTo:"head"},...(localAI?[{tag:"meta",attrs:{name:"atlas-private-local-ai",content:"enabled"},injectTo:"head" as const}]:[])]};
 }}],
 publicDir:false,
 build:{outDir:"dist-private",emptyOutDir:true,sourcemap:false,rollupOptions:{input:"private-finance.html"}},
});
