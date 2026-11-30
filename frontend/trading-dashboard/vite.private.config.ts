import {defineConfig} from "vite";
import react from "@vitejs/plugin-react";
export default defineConfig({
 plugins:[react(),{name:"private-preview-marker",transformIndexHtml(){return [{tag:"meta",attrs:{name:"atlas-private-compartment",content:"isolated"},injectTo:"head"}];}}],
 publicDir:false,
 build:{outDir:"dist-private",emptyOutDir:true,sourcemap:false,rollupOptions:{input:"private-finance.html"}},
});
