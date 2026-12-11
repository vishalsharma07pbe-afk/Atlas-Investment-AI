/** CO-24: colour-blind simulation for the coach palette. Test support, not shipped UI logic.
 * Machado, Oliveira and Fernandes (2009) matrices at full severity, applied in linear RGB. Distance is CIE76 in Lab. */
export const MIN_DELTA_E=20;      // two states closer than this, in any simulation, count as hard to tell apart
export const MIN_CONTRAST=4.5;    // a state colour on the page background, for small bold text

export type Vision="normal"|"protanopia"|"deuteranopia"|"tritanopia";
export const VISIONS:Vision[]=["normal","protanopia","deuteranopia","tritanopia"];
const MATRIX:Record<Exclude<Vision,"normal">,number[][]>={
 protanopia:[[0.152286,1.052583,-0.204868],[0.114503,0.786281,0.099216],[-0.003882,-0.048116,1.051998]],
 deuteranopia:[[0.367322,0.860646,-0.227968],[0.280085,0.672501,0.047413],[-0.011820,0.042940,0.968881]],
 tritanopia:[[1.255528,-0.076749,-0.178779],[-0.078411,0.930809,0.147602],[0.004733,0.691367,0.303900]]
};
const clamp=(v:number)=>Math.max(0,Math.min(1,v));
const toLinear=(c:number)=>{c/=255;return c<=0.04045?c/12.92:Math.pow((c+0.055)/1.055,2.4);};
export function parseHex(hex:string):[number,number,number]{
 const m=/^#([0-9a-f]{6})$/i.exec(hex.trim());
 if(!m)throw new Error("not a six-digit hex colour: "+hex);
 return [0,2,4].map(i=>parseInt(m[1].slice(i,i+2),16)) as [number,number,number];
}
export function simulate(hex:string,vision:Vision):[number,number,number]{
 const lin=parseHex(hex).map(toLinear);
 if(vision==="normal")return lin as [number,number,number];
 const m=MATRIX[vision];
 return [0,1,2].map(i=>clamp(m[i][0]*lin[0]+m[i][1]*lin[1]+m[i][2]*lin[2])) as [number,number,number];
}
export function lab([r,g,b]:[number,number,number]):[number,number,number]{
 const X=0.4124*r+0.3576*g+0.1805*b,Y=0.2126*r+0.7152*g+0.0722*b,Z=0.0193*r+0.1192*g+0.9505*b;
 const f=(t:number)=>t>0.008856?Math.cbrt(t):7.787*t+16/116;
 const fx=f(X/0.95047),fy=f(Y),fz=f(Z/1.08883);
 return [116*fy-16,500*(fx-fy),200*(fy-fz)];
}
export function deltaE(a:string,b:string,vision:Vision):number{
 const A=lab(simulate(a,vision)),B=lab(simulate(b,vision));
 return Math.hypot(A[0]-B[0],A[1]-B[1],A[2]-B[2]);
}
export function contrast(a:string,b:string):number{
 const L=(h:string)=>{const [r,g,bl]=simulate(h,"normal");return 0.2126*r+0.7152*g+0.0722*bl;};
 const [hi,lo]=[L(a),L(b)].sort((x,y)=>y-x);
 return (hi+0.05)/(lo+0.05);
}
/** Problems in a palette: pairs that look alike under some vision, and colours too faint on the page. */
export function paletteProblems(colours:Record<string,string>,background:string):string[]{
 const out:string[]=[],names=Object.keys(colours);
 for(const n of names)if(contrast(colours[n],background)<MIN_CONTRAST)out.push(n+" is too faint on the page ("+contrast(colours[n],background).toFixed(1)+":1)");
 for(let i=0;i<names.length;i++)for(let j=i+1;j<names.length;j++)for(const v of VISIONS){
  const d=deltaE(colours[names[i]],colours[names[j]],v);
  if(d<MIN_DELTA_E)out.push(names[i]+" and "+names[j]+" look alike ("+v+", "+d.toFixed(1)+")");
 }
 return out;
}
