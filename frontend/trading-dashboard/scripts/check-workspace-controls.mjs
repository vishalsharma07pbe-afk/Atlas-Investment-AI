// Fail the build if legacy inline dropdowns or accordion controls return.
import {readdir,readFile} from "node:fs/promises";
import {join,relative} from "node:path";
import {fileURLToPath} from "node:url";
import ts from "typescript";
const root=fileURLToPath(new URL("../src/",import.meta.url));
const banned=new Set(["select","details","summary"]);
const violations=[];
let files=0;
async function visit(dir){
 for(const item of await readdir(dir,{withFileTypes:true})){
  const path=join(dir,item.name);
  if(item.isDirectory()){await visit(path);continue;}
  if(!/\.[jt]sx?$/.test(item.name)||/\.(test|spec)\.[jt]sx?$/.test(item.name)||/\.d\.ts$/.test(item.name))continue;
  const source=ts.createSourceFile(path,await readFile(path,"utf8"),ts.ScriptTarget.Latest,true);
  files++;
  function scan(node){
   let tag;
   if((ts.isJsxOpeningElement(node)||ts.isJsxSelfClosingElement(node))&&ts.isIdentifier(node.tagName))tag=node.tagName.text;
   if(ts.isCallExpression(node)&&node.arguments.length&&ts.isStringLiteral(node.arguments[0])&&
      (ts.isIdentifier(node.expression)&&node.expression.text==="createElement"||
       ts.isPropertyAccessExpression(node.expression)&&node.expression.name.text==="createElement"))tag=node.arguments[0].text;
   if(banned.has(tag)){
    const pos=source.getLineAndCharacterOfPosition(node.getStart(source));
    violations.push(relative(root,path)+":"+(pos.line+1)+" <"+tag+">");
   }
   ts.forEachChild(node,scan);
  }
  scan(source);
 }
}
await visit(root);
if(!files)throw Error("No production source files audited");
if(violations.length)throw Error("Use WorkspaceFilters, WorkspaceChoicePicker or ReportDialog instead of native inline controls:\n"+violations.join("\n"));
console.log("Workspace control audit: "+files+" production files, zero legacy dropdown/accordion tags");
