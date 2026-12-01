// The exact locally bundled reference artwork is selected by --atlas-hero.
// No replacement drawing or remote service. The common header uses a star mark.
export default function AtlasAssistantMark({className=""}:{className?:string}){
 return <span className={"atlas-assistant-mark "+className} aria-hidden="true"/>;
}
