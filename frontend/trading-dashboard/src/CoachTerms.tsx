import {ReportDialog} from "./WorkspaceUI";
import {termsIn,type Term} from "./coachLanguage";

/** CO-22: a short tap-to-read note for each specialist term used on Layers 1 and 2.
 * Plain beginner language, no advice. Opens from an accessible report button. */
export const TERM_NOTES:Record<Term,string>={
 "similar funds":"Other funds in the same category, plan and option, so the comparison is fair.",
 "Riskometer":"A coloured dial shown on every fund. It rates how much the fund's value can swing, from low to very high.",
 "exit load":"A fee some funds charge if you take your money out soon after putting it in.",
 "benchmark":"A public index, like the Nifty 50, that a fund is measured against.",
 "SIP":"A Systematic Investment Plan. A fixed amount goes into a fund every month.",
 "category":"The type of fund set by the regulator, such as Large Cap or Flexi Cap.",
 "no longer listed":"The fund has closed or merged and is not on the official list any more."
};
export const TERMS_TITLE="What these words mean";

/** Pass every string the component shows on Layers 1 and 2. Renders nothing when no term is used. */
export default function CoachTerms({strings}:{strings:string[]}){
 const used=termsIn(strings);
 if(!used.length)return null;
 return <ReportDialog title={TERMS_TITLE} className="coach-terms" retainContent>
  <dl>{used.map(t=><div key={t}><dt>{t}</dt><dd>{TERM_NOTES[t]}</dd></div>)}</dl>
 </ReportDialog>;
}
