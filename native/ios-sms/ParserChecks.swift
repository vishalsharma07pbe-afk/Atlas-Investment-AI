import Foundation
@main struct ParserChecks {
    static func main() throws {
        let rule=ApprovedRule(sender:"TESTBANK",template:"INR {amount} debited on {date}.",direction:"debit",method:"UPI")
        let now=PaymentParser.formatter().date(from:"2026-12-01")!
        let a=try PaymentParser.extract(sender:"TESTBANK",body:"INR 150.25 debited on 2026-11-29.",rules:[rule],now:now)!
        precondition(a.paise==15025 && a.kind=="Unclassified debit")
        let b=try PaymentParser.extract(sender:"TESTBANK",body:"INR 150.25 debited on 2026-11-29.",rules:[rule],now:now)!
        precondition(a.id != b.id) // Equal messages are not authenticated duplicates.
        for body in ["OTP 123456","INR 150.25 debited on 2026-02-30.","INR 150.25 debited on 2026-12-02.","INR 0 debited on 2026-11-29.","INR 150.25 debited on 2026-11-29. account 1234","INR 150.25 debited on 2026-11-29. https://example.com"] {
            let rejected=try PaymentParser.extract(sender:"TESTBANK",body:body,rules:[rule],now:now)
            precondition(rejected==nil)
        }
        let wrong=try PaymentParser.extract(sender:"OTHER",body:"INR 150.25 debited on 2026-11-29.",rules:[rule],now:now)
        precondition(wrong==nil)
        let ambiguous=try PaymentParser.extract(sender:"TESTBANK",body:"INR 150.25 debited on 2026-11-29.",rules:[rule,rule],now:now)
        precondition(ambiguous==nil)
        let raw=try JSONEncoder().encode(Packet(entries:[a]))
        let packet=try JSONSerialization.jsonObject(with:raw) as! [String:Any]
        let row=(packet["entries"] as! [[String:Any]])[0]
        precondition(Set(row.keys)==Set(["id","date","paise","kind","method","category","source","status","confidence"]))
        precondition(row["source"] as? String=="Sanitized SMS notice")
        let restored=try JSONDecoder().decode(Observation.self,from:JSONEncoder().encode(a))
        precondition(restored.id==a.id)
        let masked=ApprovedRule(sender:"TESTBANK",template:"INR {amount} debited from account {masked_id} on {date}.",direction:"debit",method:"UPI")
        let accepted=try PaymentParser.extract(sender:"TESTBANK",body:"INR 150.25 debited from account XX9876 on 2026-11-29.",rules:[masked],now:now)!
        precondition(accepted.paise==15025)
        let maskedRow=try JSONSerialization.jsonObject(with:JSONEncoder().encode(accepted)) as! [String:Any]
        precondition(maskedRow["account"]==nil && maskedRow["sender"]==nil)
        for body in ["INR 150.25 debited from account 123456789012 on 2026-11-29.","INR 150.25 debited from account XX123456 on 2026-11-29.","INR 150.25 debited from account XX9876 on 2026-11-29. OTP 123456"] {
            let rejected=try PaymentParser.extract(sender:"TESTBANK",body:body,rules:[masked],now:now)
            precondition(rejected==nil)
        }
        let merchant=ApprovedRule(sender:"TESTBANK",template:"INR {amount} debited at {merchant} on {date}.",direction:"debit",method:"UPI")
        let hint=try PaymentParser.extract(sender:"TESTBANK",body:"INR 150.25 debited at FLIPKART on 2026-11-29.",rules:[merchant],now:now)!
        precondition(hint.category=="Shopping" && hint.kind=="Unclassified debit")
        let hintData=try JSONEncoder().encode(hint)
        precondition(!String(decoding:hintData,as:UTF8.self).contains("FLIPKART"))
        let hintRestored=try JSONDecoder().decode(Observation.self,from:hintData)
        precondition(hintRestored.category=="Shopping")
        let unknown=try PaymentParser.extract(sender:"TESTBANK",body:"INR 150.25 debited at PRIVATE PERSON on 2026-11-29.",rules:[merchant],now:now)
        precondition(unknown==nil)
        print("iOS selected-payment parser checks passed")
    }
}
