import {defineConfig} from "vite";
import react from "@vitejs/plugin-react";
export default defineConfig({
  // Private workspace has no dev refresh runtime; its CSP deliberately forbids sockets and inline scripts.
  plugins:[react({exclude:/\/privateFinance\//})],
  build:{
    rollupOptions:{
      input:{main:"index.html",privateFinance:"private-finance.html"},
      output:{
        manualChunks:{
          "react-vendor":["react","react-dom"],
          "chart-vendor":["lightweight-charts"]
        }
      }
    }
  },
  server:{
    host:"0.0.0.0",
    port:5173,
    proxy:{
      "/api":{target:"http://backend:8080",changeOrigin:false,configure:proxy=>{proxy.on("proxyReq",req=>req.removeHeader("X-Atlas-Service-Token"));}},
      "/intelligence":{target:"http://intelligence:8000",changeOrigin:true,rewrite:path=>path.replace(/^\/intelligence/,""),configure:proxy=>{proxy.on("proxyReq",req=>req.removeHeader("X-Atlas-Service-Token"));}}
    }
  }
});
