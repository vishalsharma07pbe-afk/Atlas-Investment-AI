import {allThemes,palettes,themeLabel,type AtlasTheme} from "./atlasThemes";
export default function AtlasThemePicker({value,onChange}:{value:AtlasTheme;onChange:(v:AtlasTheme)=>void}){
 return <div className="atlas-theme-grid" role="group" aria-label="Theme">{allThemes.map(t=>{const p=t==="system"?null:palettes[t];return <button type="button" key={t} className={value===t?"selected":""} aria-label={t==="dark"?"Dark":t==="light"?"Light":themeLabel(t)} aria-pressed={value===t} onClick={()=>onChange(t)}><span className="atlas-theme-swatch" style={{background:p?"linear-gradient(120deg,"+p.base+" 5%,"+p.surface+" 48%,"+p.primary+" 100%)":"linear-gradient(120deg,#10152a 48%,#eef3ff 52%)"}} aria-hidden="true"/><span>{themeLabel(t)}</span></button>})}</div>;
}
