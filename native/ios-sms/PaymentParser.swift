import Foundation

enum PreviewError: Error { case rejected }
struct ApprovedRule: Codable {
    let sender: String
    let template: String
    let direction: String
    let method: String
}
struct Observation: Codable {
    let id: String
    let date: String
    let paise: Int64
    let kind: String
    let method: String
    let category: String
    let source = "Sanitized SMS notice"
    let status = "Pending"
    let confidence = "Reported"
    enum CodingKeys: String, CodingKey { case id,date,paise,kind,method,category,source,status,confidence }
    init(date: String, paise: Int64, direction: String, method: String, category: String = "Review") {
        self.id = UUID().uuidString.lowercased()
        self.date = date; self.paise = paise
        self.kind = direction == "debit" ? "Unclassified debit" : "Unclassified credit"
        self.method = method; self.category = category
    }
    // Verify constant fields when reading the encrypted local outbox.
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        date = try c.decode(String.self, forKey: .date)
        paise = try c.decode(Int64.self, forKey: .paise)
        kind = try c.decode(String.self, forKey: .kind)
        method = try c.decode(String.self, forKey: .method)
        category = try c.decode(String.self, forKey: .category)
        guard UUID(uuidString:id)?.uuidString.lowercased() == id,
              (category == "Review" || (kind == "Unclassified debit" && PaymentParser.merchantCategories.contains(category))),
              try c.decode(String.self, forKey:.source) == source,
              try c.decode(String.self, forKey:.status) == status,
              try c.decode(String.self, forKey:.confidence) == confidence,
              ["Unclassified debit","Unclassified credit"].contains(kind),
              PaymentParser.methods.contains(method), paise > 0, paise <= 100_000_000_000
        else { throw PreviewError.rejected }
    }
}
struct Packet: Encodable {
    let schema_version = 2
    let currency = "INR"
    let entries: [Observation]
}
enum PaymentParser {
    static let merchants: [String:String] = ["SWIGGY":"Food","ZOMATO":"Food","FLIPKART":"Shopping","AMAZON INDIA":"Shopping","MYNTRA":"Shopping","BIGBASKET":"Groceries","BLINKIT":"Groceries","ZEPTO":"Groceries","IRCTC":"Travel","MAKEMYTRIP":"Travel","INDIGO":"Travel","UBER":"Transport","OLA":"Transport"]
    static let merchantCategories = Set(merchants.values)
    static let merchantPattern = #"(?<merchant>AMAZON INDIA|MAKEMYTRIP|BIGBASKET|FLIPKART|BLINKIT|INDIGO|MYNTRA|SWIGGY|ZOMATO|IRCTC|ZEPTO|UBER|OLA)"#
    static let methods = ["UPI","Bank","Debit card","Credit card","Credit card UPI","NEFT","IMPS","RTGS","Bank auto debit"]
    static let security = #"\b(?:otp|one[\s-]*time|passcode|password|pin|cvv|verification|verify|authentication|login|sign[\s-]*in|security code|aadhaar|aadhar|pan)\b"#
    static let unsafe = #"https?://|www\.|[\r\n]|[A-Z]{5}\d{4}[A-Z]"#
    static func matches(_ value:String,_ regex:String,caseInsensitive:Bool=false)->Bool {
        value.range(of:regex,options:caseInsensitive ? [.regularExpression,.caseInsensitive] : [.regularExpression]) != nil
    }
    static func formatter()->DateFormatter {
        let f=DateFormatter();f.locale=Locale(identifier:"en_US_POSIX");f.calendar=Calendar(identifier:.gregorian)
        f.timeZone=TimeZone(identifier:"Asia/Kolkata");f.dateFormat="yyyy-MM-dd";f.isLenient=false;return f
    }
    static func compiled(_ rule:ApprovedRule)throws->NSRegularExpression {
        guard matches(rule.sender,#"^[A-Za-z0-9-]{2,32}$"#),
              matches(rule.sender,#"[A-Za-z]"#) || matches(rule.sender,#"^[0-9]{3,8}$"#),
              ["debit","credit"].contains(rule.direction),methods.contains(rule.method),
              (15...180).contains(rule.template.count), !matches(rule.template,security,caseInsensitive:true),
              !rule.template.contains("\u{1}") else {throw PreviewError.rejected}
        let parts=rule.template.replacingOccurrences(of:"{amount}",with:"\u{1}{amount}\u{1}")
            .replacingOccurrences(of:"{date}",with:"\u{1}{date}\u{1}")
            .replacingOccurrences(of:"{masked_id}",with:"\u{1}{masked_id}\u{1}")
            .replacingOccurrences(of:"{merchant}",with:"\u{1}{merchant}\u{1}").components(separatedBy:"\u{1}")
        var amount=0,date=0,masked=0,merchant=0,pattern="\\A"
        for part in parts {
            if part=="{amount}" {amount+=1;pattern += #"(?<amount>(?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,2})?)"#}
            else if part=="{date}" {date+=1;pattern += #"(?<date>20[0-9]{2}-[0-9]{2}-[0-9]{2})"#}
            else if part=="{masked_id}" {masked+=1;pattern += #"(?:[Xx*]{2,12}[0-9]{2,4})"#}
            else if part=="{merchant}" {merchant+=1;pattern += merchantPattern}
            else {
                guard matches(part,#"\A[A-Za-z ₹.,:;()/\-]*\z"#) else {throw PreviewError.rejected}
                pattern += NSRegularExpression.escapedPattern(for:part)
            }
        }
        guard amount==1,date==1,masked<=1,merchant<=1 else {throw PreviewError.rejected}
        return try NSRegularExpression(pattern:pattern+"\\z")
    }
    // A Shortcut supplies the explicitly selected sender and message. There is
    // no trusted provider message ID on iOS; retain a distinct UUID per capture.
    // Identical amounts are not automatically collapsed.
    static func extract(sender:String, body:String, rules:[ApprovedRule], now:Date=Date())throws->Observation? {
        guard body.utf8.count<=4096,sender.utf8.count<=64,
              !matches(body,security,caseInsensitive:true),!matches(body,unsafe,caseInsensitive:true) else{return nil}
        let text=body.trimmingCharacters(in:.whitespaces)
        let range=NSRange(text.startIndex..<text.endIndex,in:text)
        let f=formatter()
        var result:Observation?
        for rule in rules where rule.sender.caseInsensitiveCompare(sender) == .orderedSame {
            guard let m=try compiled(rule).firstMatch(in:text,range:range),
                  let a=Range(m.range(withName:"amount"),in:text),
                  let d=Range(m.range(withName:"date"),in:text) else{continue}
            if result != nil{return nil}
            let date=String(text[d])
            guard let parsed=f.date(from:date),f.string(from:parsed)==date,date<=f.string(from:now) else{return nil}
            let parts=text[a].split(separator:".",omittingEmptySubsequences:false)
            guard let whole=Int64(parts[0]),let fraction=Int64(parts.count==2 ? String((String(parts[1])+"00").prefix(2)) : "00") else{return nil}
            let paise=whole*100+fraction
            guard paise>0,paise<=100_000_000_000 else{return nil}
            var category="Review"
            if rule.direction=="debit",rule.template.contains("{merchant}"),let range=Range(m.range(withName:"merchant"),in:text) {
                category=merchants[String(text[range])] ?? "Review"
            }
            result=Observation(date:date,paise:paise,direction:rule.direction,method:rule.method,category:category)
        }
        return result
    }
}
