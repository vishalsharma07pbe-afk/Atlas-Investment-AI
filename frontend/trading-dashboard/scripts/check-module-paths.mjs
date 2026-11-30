import {readdir} from "node:fs/promises";import {join} from "node:path";
const paths=new Map();
async function visit(dir){for(const item of await readdir(dir,{withFileTypes:true})){const path=join(dir,item.name);if(item.isDirectory())await visit(path);else if(/\.tsx?$/.test(item.name)){const key=path.replace(/\.tsx?$/,"").toLowerCase();if(paths.has(key))throw Error("Case-insensitive TypeScript module collision: "+paths.get(key)+" and "+path);paths.set(key,path);}}}
await visit("src");console.log("No case-insensitive TypeScript module collisions");
