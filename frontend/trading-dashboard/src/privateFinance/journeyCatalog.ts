// Closed public templates. No identifiers or private text in cases, links or source queries.
// Guidance to confirm current rules externally, not automated eligibility, legal advice or submission.
import {journeys,type JourneyKey,type SourceKey} from "./knowledge";
import {jurisdictions} from "./jurisdictions";
export type JourneyStep={id:string;title:string;source:SourceKey;kind:"Required review"|"Conditional review"|"External action";document:string;detail:string;urgent?:true};
export type JourneyTemplate={title:string;scope:string;eligibility:string;costs:string;target:string;version:number;steps:readonly JourneyStep[];legacy?:JourneyKey;stateRequired?:true};
const step=(id:string,title:string,source:SourceKey,kind:JourneyStep["kind"],document:string,detail:string,urgent?:true):JourneyStep=>({id,title,source,kind,document,detail,...(urgent?{urgent}:{})});
const legacyDocuments:Record<JourneyKey,Record<string,{document:string;detail:string;source?:SourceKey}>>={
 "ITR preparation":{
 period:{document:"Official applicable return-form instructions",detail:"Confirm income year, residency, income classes, and form eligibility with the portal or qualified adviser."},
 salary:{document:"Applicable salary certificate and computation",detail:"Check salary, allowances and withholding. Keep employer and tax identifiers outside ATLAS."},
 ais:{document:"AIS, Form 26AS and independent records",detail:"Reconcile income and credits; investigate discrepancies rather than treating the statements as complete."},
 other:{document:"Relevant interest, dividend, gain or rental records",detail:"Use the tax workspace for supported components; complex income needs professional assessment."},
 deductions:{document:"Applicable deduction evidence",detail:"Confirm regime-specific eligibility; do not assume deductions."},
 compare:{document:"Reviewed tax computation",detail:"Compare supported regimes and confirm official calculation."},
 filing:{document:"Applicable return and payment acknowledgment",detail:"File and pay directly through the official portal only."},
 verify:{document:"Official verification acknowledgment",detail:"Confirm actual verification status and keep acknowledgment externally."}},
 "Buy a property":{
 budget:{document:"Recorded affordability and acquisition-cost estimates",detail:"Use the property module; maintain emergency reserves and compare financing."},
 registration:{document:"Project registration and disclosures, if applicable",detail:"Verify applicability directly with state RERA and independent counsel."},
 title:{document:"Title chain, seller authority and encumbrance review",detail:"Independent lawyer must assess original records; ATLAS cannot certify title."},
 plan:{document:"Sanctioned plans, land use and applicable approvals",detail:"Confirm actual property type and local rules."},
 completion:{document:"Applicable completion or occupancy certificate",detail:"Confirm document requirements and authenticity externally."},
 agreement:{document:"Draft agreement and payment terms",detail:"Have counsel review obligations and risks."},
 cost:{document:"Official state duty and registration assessment",detail:"Use the property module's applicable state and assessed costs; do not guess rates.",source:"propertyRegistration"},
 transfer:{document:"Registered conveyance and applicable post-transfer records",detail:"Complete formalities independently; record only sanitized asset values."}},
 "Protect bank savings":{
 bank:{document:"Official DICGC coverage information",detail:"Confirm the institution is covered; no account identifiers needed."},
 sum:{document:"Owner-confirmed aggregate deposit and interest amounts",detail:"Review deposits in the same right and capacity; do not combine unrelated ownership."},
 term:{document:"Official deposit terms",detail:"Check interest, taxation, premature withdrawal and maturity."},
 options:{document:"Official eligible alternative product terms",detail:"Compare access, protection and suitability, not return alone."}},
 "Prepare for retirement":{
 expenses:{document:"Retirement spending assumptions and horizon",detail:"Use inflation-adjusted scenarios, not a guaranteed corpus."},
 epf:{document:"Official EPF participation and contribution records",detail:"Confirm eligibility and actual balance externally."},
 nps:{document:"Official NPS sector and exit terms",detail:"Check applicable access rules and market risk; no guaranteed pension."},
 savings:{document:"Applicable scheme access, tax and maturity terms",detail:"Confirm lock-in and reserve needs."},
 review:{document:"Portfolio risk and diversification review",detail:"Use existing research and wealth workspaces; no automatic allocation."}}
};
const legacy=(key:JourneyKey,eligibility:string,costs:string,target:string,stateRequired?:true):JourneyTemplate=>({title:key,scope:journeys[key].scope,eligibility,costs,target,version:1,legacy:key,...(stateRequired?{stateRequired}:{}),steps:journeys[key].steps.map(s=>{const d=legacyDocuments[key][s.id];if(!d)throw Error("Missing journey review definition");return step(s.id,s.text,d.source??s.source,s.type==="External action"?"External action":s.type.startsWith("Conditional")?"Conditional review":"Required review",d.document,d.detail);})});
export const catalog={
 tax:legacy("ITR preparation","Confirm applicable tax year, residency, income classes and return form with the tax portal or a qualified adviser.","Confirm actual tax, filing charges and any late-payment consequences; no assumed fee.","pf-guidance"),
 property:legacy("Buy a property","Confirm state, property type, ownership structure and applicable RERA/registration requirements with counsel.","Use the jurisdiction-specific property workspace and actual assessed costs.","pf-guidance",true),
 deposits:legacy("Protect bank savings","Confirm bank coverage and ownership capacity; no account number needed.","Check deposit rates, taxes, premature withdrawal penalties and charges.","pf-invest"),
 retirement:legacy("Prepare for retirement","Check scheme participation, employment status and access restrictions separately.","Confirm contribution limits, charges, tax and exit terms.","pf-wealth"),
 banking:{title:"Open or review a bank account",scope:"India · bank-specific eligibility and requirements must be confirmed with the provider.",eligibility:"Confirm account category, resident status and eligibility directly with a regulated institution.",costs:"Check minimum balance conditions, service fees, withdrawal limits and any account charges; never assume a free account.",target:"pf-money",version:1,steps:[
 step("choose","Compare eligible account types and provider","dicgc","Required review","Official product terms","Check provider regulation and deposit insurance applicability."),
 step("kyc","Confirm provider's identity and KYC requirements","bankingComplaints","External action","Provider's official KYC checklist","Supply original identity documents only directly to the provider."),
 step("fees","Review charges, limits and access conditions","bankingComplaints","Required review","Schedule of charges","Confirm current fees and service conditions."),
 step("security","Set up secure access and transaction alerts","cyberFraud","External action","Provider security settings","Never share a PIN, password or OTP with ATLAS."),
 step("record","Record an anonymous wallet only","dicgc","Required review","Owner-confirmed opening balance","Use Money in & out. Do not link a bank or import raw statements.")]},
 savings:{title:"Start a savings or government scheme",scope:"India · compare only applicable official schemes; no entitlement or rate guarantee.",eligibility:"Check age, residency, account type, existing contributions and statutory scheme limits.",costs:"Check minimum/maximum deposits, lock-in, tax, fees and early withdrawal terms.",target:"pf-guidance",version:1,steps:[
 step("purpose","Define horizon, capital and liquidity need","sebi","Required review","Personal target","Protect near-term expenses and emergency reserves."),
 step("compare","Compare official scheme terms","savings","Required review","Current scheme terms","Check rates and availability with official issuer."),
 step("eligibility","Confirm eligibility and permitted deposits","ppfScheme","Conditional review","Applicable scheme eligibility evidence","If PPF is not considered, mark the PPF-specific review not applicable."),
 step("open","Open the selected product externally","savings","External action","Provider application checklist","Do not submit credentials or money through ATLAS."),
 step("track","Record asset, maturity and reminders","savings","Required review","Sanitized amount and maturity date","Use recorded assets, not assumed returns.")]},
 loan:{title:"Compare, take or repay a loan",scope:"India · no approval, lender contact, automated application or repayment.",eligibility:"Confirm lender requirements, collateral and ability to repay; check actual offer scope.",costs:"Compare APR, interest, charges, penalties, taxes and early repayment conditions.",target:"pf-protection",version:1,steps:[
 step("capacity","Review cash flow, obligations and reserve","loanKfs","Required review","Recorded budget and obligations","Use existing debt and affordability scenarios."),
 step("offer","Compare official offer and Key Facts Statement where applicable","loanKfs","Required review","Offer and KFS","Confirm all charges and rate-reset conditions externally."),
 step("docs","Confirm required application or closure documents","loanKfs","External action","Lender's applicable checklist","Original income, KYC and collateral records stay outside ATLAS."),
 step("schedule","Review repayment, prepayment and stress scenarios","loanKfs","Required review","Actual repayment schedule","Do not treat a lower EMI as lower total cost."),
 step("close","Obtain closure evidence or release of security if applicable","bankingComplaints","Conditional review","Closure letter / release documents","Review balance and update only confirmed amounts.")]},
 insurance:{title:"Choose or renew insurance",scope:"India · product terms and policyholder circumstances determine coverage; no insurance advice or purchase.",eligibility:"Confirm coverage need and eligibility with a licensed provider; assess dependants without names.",costs:"Review premium, exclusions, deductibles, limits, waiting periods and renewal changes.",target:"pf-protection",version:1,steps:[
 step("need","Assess coverage and existing protection","insuranceConsumer","Required review","Coverage summary","Do not add overlapping benefits blindly."),
 step("terms","Compare actual policy wording and exclusions","insuranceConsumer","Required review","Policy wording and official illustration","No assumption that a condition is covered."),
 step("eligibility","Confirm underwriting and applicable disclosure requirements","insuranceConsumer","External action","Provider-specific proposal checklist","Sensitive disclosures go directly to the insurer."),
 step("renew","Confirm purchase or renewal externally","insuranceConsumer","External action","Provider confirmation","No premium payment through ATLAS."),
 step("review","Record anonymous coverage and renewal date","insuranceConsumer","Required review","Sanitized policy summary","Set review date in protection workspace.")]},
 claim:{title:"Prepare an insurance claim",scope:"India · actual claim requirements and timelines are policy-specific; no guaranteed payment.",eligibility:"Confirm covered event, policy status, claimant authority and provider-specific conditions.",costs:"Check applicable deductibles, excluded amounts and documentation costs; no assumed settlement amount.",target:"pf-protection",version:1,steps:[
 step("notify","Contact insurer promptly through official channel","insuranceConsumer","External action","Policyholder's official contact details","Follow provider-specific notification requirements."),
 step("terms","Check applicable claim conditions and required evidence","insuranceConsumer","Required review","Policy wording and claim checklist","Avoid assuming coverage or uploading medical/identity records here."),
 step("submit","Submit claim and documents directly to insurer","insuranceConsumer","External action","Provider claim form / supporting evidence","Retain acknowledgment externally."),
 step("follow","Review claim response and any outstanding requirement","insuranceConsumer","Required review","Claim decision","Do not count expected proceeds as cash."),
 step("escalate","Consider official grievance route if unresolved","insuranceGrievance","Conditional review","Provider complaint response","Check current escalation conditions with IRDAI.")]},
 nomination:{title:"Review nominations",scope:"India · nomination rules differ by asset and law; not a succession or ownership determination.",eligibility:"Confirm nominee procedures and capacity with each relevant provider.",costs:"Confirm provider charges and update requirements; no assumed fee.",target:"pf-family",version:1,steps:[
 step("inventory","Identify applicable asset and insurance categories","securitiesNomination","Required review","Anonymous asset inventory","No nominee identity is collected."),
 step("bank","Check bank/deposit nomination requirements externally","bankingComplaints","Conditional review","Bank nomination checklist","Follow the provider's current process."),
 step("market","Review demat and mutual fund nomination options","securitiesNomination","Conditional review","Provider nomination instructions","Check actual holding structure."),
 step("insurance","Review insurance nomination where applicable","insuranceConsumer","Conditional review","Insurer's official process","Keep originals outside ATLAS."),
 step("review","Confirm provider acknowledgment and schedule review","securitiesNomination","External action","Acknowledgment of nomination update","Nomination does not establish inheritance rights.")]},
 inheritance:{title:"Prepare inheritance and estate review",scope:"India · personal law, state, domicile, asset ownership and succession circumstances vary; professional review required.",eligibility:"Confirm applicable law and claimant authority with an independent lawyer.",costs:"Confirm applicable court, legal, valuation, registration and tax costs independently.",target:"pf-family",version:1,stateRequired:true,steps:[
 step("law","Determine applicable succession law with counsel","succession","Required review","Legal assessment","Do not infer heirs or entitlement from relationships."),
 step("inventory","Review asset and liability inventory","succession","Required review","Sanitized inventory","Do not record identities or original documents."),
 step("will","Review will, probate or succession requirements as applicable","succession","Conditional review","Counsel's applicable document list","No legal document drafting or certification."),
 step("provider","Confirm each provider's transmission requirements","securitiesNomination","Required review","Official provider checklist","Check nomination and legal authority independently."),
 step("transfer","Complete legally authorized external formalities","succession","External action","Verified legal orders / provider acknowledgments","No asset transfer or filing inside ATLAS.")]},
 fraud:{title:"Respond to suspected financial fraud",scope:"India · urgent response, not an investigation, guarantee of recovery or official complaint filing.",eligibility:"Any suspected unauthorized activity: do not wait for a financial checklist or stale evidence to seek help.",costs:"Never pay a recovery agent or disclose credentials; use official channels.",target:"pf-capture",version:1,steps:[
 step("secure","Immediately contact bank/provider through a trusted official channel","bankingComplaints","External action","Provider security contact","Ask about securing access and affected payment instruments.",true),
 step("report","Report financial cyber fraud promptly via 1930 and official cybercrime portal","cyberFraud","External action","Official reporting channel","Do not delay reporting while completing this checklist.",true),
 step("preserve","Preserve evidence securely outside ATLAS","cyberFraud","Required review","Original evidence kept separately","Do not delete records or share secrets with third parties."),
 step("review","Record only sanitized disputed payment if already in ledger","bankingComplaints","Required review","Anonymous transaction record","Use dispute review; do not assume reversal."),
 step("escalate","Review official complaint and escalation options","bankOmbudsman","Conditional review","Provider complaint response","Check current eligibility and time limits directly with RBI.")]},
 complaint:{title:"Resolve a banking or payment complaint",scope:"India · provider and ombudsman eligibility depend on current official rules.",eligibility:"Confirm regulated entity, grievance type, dates and applicable route.",costs:"Check official process and avoid unofficial recovery or complaint agents.",target:"pf-capture",version:1,steps:[
 step("provider","Raise complaint directly with regulated provider","bankingComplaints","External action","Provider complaint acknowledgment","Keep reference identifiers outside ATLAS."),
 step("response","Review provider response and outstanding issue","bankOmbudsman","Required review","Response and relevant records","Confirm current escalation deadlines."),
 step("eligible","Check current RBI scheme eligibility","bankOmbudsman","Required review","Official eligibility guidance","No automatic eligibility conclusion."),
 step("escalate","Submit through official route if applicable","bankingComplaints","Conditional review","External complaint form","Do not submit through ATLAS."),
 step("outcome","Record resolution only when actually received","bankOmbudsman","Required review","Provider decision","Keep a disputed movement unresolved until evidence supports it.")]}
} as const satisfies Record<string,JourneyTemplate>;
export type TemplateKey=keyof typeof catalog;
export const templateKeys=Object.keys(catalog) as TemplateKey[];
export const journeyJurisdictions=["India — national",...jurisdictions] as const;
export function template(k:TemplateKey):JourneyTemplate{return catalog[k];}
