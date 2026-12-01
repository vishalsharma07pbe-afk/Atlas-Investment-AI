import Foundation
import CryptoKit
import Security
import BackgroundTasks

struct Pairing: Codable {
    let version: Int
    let mode: String
    let endpoint: String
    let certificateSha256: String
    let token: String
    let eventKey: String
    let startDate: String
    let rules: [ApprovedRule]
    static func privateIP(_ host:String)->Bool {
        let fields=host.split(separator:".",omittingEmptySubsequences:false)
        guard fields.count==4 else{return false}
        let numbers=fields.compactMap{Int($0)}
        guard numbers.count==4,zip(fields,numbers).allSatisfy({ String($0.0)==String($0.1) && (0...255).contains($0.1) }) else{return false}
        return numbers[0]==10 || (numbers[0]==172 && (16...31).contains(numbers[1])) || (numbers[0]==192 && numbers[1]==168)
    }
    static func parse(_ data:Data)throws->Pairing {
        guard data.count<=64000,
              let obj=try JSONSerialization.jsonObject(with:data) as? [String:Any],
              Set(obj.keys)==Set(["version","mode","endpoint","certificateSha256","token","eventKey","startDate","rules"]),
              let rows=obj["rules"] as? [[String:Any]],
              rows.allSatisfy({Set($0.keys)==Set(["sender","template","direction","method"])}) else{throw PreviewError.rejected}
        let p=try JSONDecoder().decode(Pairing.self,from:data)
        try p.validate();return p
    }
    func validate()throws {
        guard version==1,mode=="approved-test-device",
              let u=URLComponents(string:endpoint),u.scheme=="https",u.user==nil,u.password==nil,u.query==nil,u.fragment==nil,
              u.path=="/v1/sms/observations",let host=u.host,Self.privateIP(host),let port=u.port,(1...65535).contains(port),
              PaymentParser.matches(certificateSha256,#"\A[a-f0-9]{64}\z"#),
              PaymentParser.matches(token,#"\A[A-Za-z0-9_-]{43}\z"#),Data(base64Encoded:eventKey)?.count==32,
              (1...50).contains(rules.count) else{throw PreviewError.rejected}
        for rule in rules {_ = try PaymentParser.compiled(rule)}
    }
}
private struct DeviceState: Codable {
    let pairing:Pairing
    var enabled:Bool
    var generation:UUID
    var pending:[Observation]
}
private enum ProtectedStore {
    static let domain="com.atlas.sms.preview.ios.state.v1"
    static var query:[String:Any] { [kSecClass as String:kSecClassGenericPassword,kSecAttrService as String:domain,kSecAttrAccount as String:"device-key"] }
    static func location()throws->URL {
        var dir=try FileManager.default.url(for:.applicationSupportDirectory,in:.userDomainMask,appropriateFor:nil,create:true).appendingPathComponent("AtlasSMS",isDirectory:true)
        try FileManager.default.createDirectory(at:dir,withIntermediateDirectories:true,attributes:[.protectionKey:FileProtectionType.completeUntilFirstUserAuthentication])
        var values=URLResourceValues();values.isExcludedFromBackup=true;try dir.setResourceValues(values)
        return dir.appendingPathComponent("state.enc")
    }
    static func key(create:Bool)throws->SymmetricKey {
        var q=query;q[kSecReturnData as String]=true;q[kSecMatchLimit as String]=kSecMatchLimitOne
        var item:CFTypeRef?
        let status=SecItemCopyMatching(q as CFDictionary,&item)
        if status==errSecSuccess,let data=item as? Data,data.count==32{return SymmetricKey(data:data)}
        guard status==errSecItemNotFound,create else{throw PreviewError.rejected}
        let key=SymmetricKey(size:.bits256)
        var add=query;add[kSecValueData as String]=key.withUnsafeBytes{Data($0)}
        add[kSecAttrAccessible as String]=kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        guard SecItemAdd(add as CFDictionary,nil)==errSecSuccess else{throw PreviewError.rejected}
        return key
    }
    static func read()throws->DeviceState? {
        let url=try location()
        guard FileManager.default.fileExists(atPath:url.path) else{return nil}
        let size=(try url.resourceValues(forKeys:[.fileSizeKey])).fileSize ?? 0
        guard (28...1_000_000).contains(size) else{throw PreviewError.rejected}
        let box=try AES.GCM.SealedBox(combined:Data(contentsOf:url))
        let clear=try AES.GCM.open(box,using:key(create:false),authenticating:Data(domain.utf8))
        let state=try JSONDecoder().decode(DeviceState.self,from:clear)
        try state.pairing.validate()
        guard state.pending.count<=500,Set(state.pending.map(\.id)).count==state.pending.count else{throw PreviewError.rejected}
        return state
    }
    static func write(_ state:DeviceState)throws {
        let url=try location()
        let key=try key(create:!FileManager.default.fileExists(atPath:url.path))
        let clear=try JSONEncoder().encode(state)
        guard clear.count<950_000,let box=try AES.GCM.seal(clear,using:key,authenticating:Data(domain.utf8)).combined else{throw PreviewError.rejected}
        try box.write(to:url,options:[.atomic,.completeFileProtectionUntilFirstUserAuthentication])
    }
    static func erase()throws {
        let url=try location()
        if FileManager.default.fileExists(atPath:url.path){try FileManager.default.removeItem(at:url)}
        let status=SecItemDelete(query as CFDictionary)
        guard status==errSecSuccess||status==errSecItemNotFound else{throw PreviewError.rejected}
    }
}
private final class PinnedSession: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
    let fingerprint:String
    let host:String
    init(fingerprint:String,host:String){self.fingerprint=fingerprint;self.host=host}
    static func hash(_ data:Data)->String { SHA256.hash(data:data).map{String(format:"%02x",$0)}.joined() }
    func urlSession(_ session:URLSession,didReceive challenge:URLAuthenticationChallenge,completionHandler:@escaping (URLSession.AuthChallengeDisposition,URLCredential?)->Void) {
        guard challenge.protectionSpace.authenticationMethod==NSURLAuthenticationMethodServerTrust,
              challenge.protectionSpace.host==host,let trust=challenge.protectionSpace.serverTrust,
              let chain=SecTrustCopyCertificateChain(trust) as? [SecCertificate],let leaf=chain.first,
              Self.hash(SecCertificateCopyData(leaf) as Data)==fingerprint,
              SecTrustSetPolicies(trust,SecPolicyCreateSSL(true,host as CFString))==errSecSuccess,
              SecTrustSetAnchorCertificates(trust,[leaf] as CFArray)==errSecSuccess,
              SecTrustSetAnchorCertificatesOnly(trust,true)==errSecSuccess,
              SecTrustEvaluateWithError(trust,nil) else{completionHandler(.cancelAuthenticationChallenge,nil);return}
        completionHandler(.useCredential,URLCredential(trust:trust))
    }
    func urlSession(_ session:URLSession,task:URLSessionTask,willPerformHTTPRedirection response:HTTPURLResponse,newRequest request:URLRequest,completionHandler:@escaping (URLRequest?)->Void){completionHandler(nil)}
    static func deliver(_ pairing:Pairing,_ packet:Packet)async throws {
        guard let url=URL(string:pairing.endpoint),let host=url.host else{throw PreviewError.rejected}
        let raw=try JSONEncoder().encode(packet)
        guard raw.count>0,raw.count<=512000 else{throw PreviewError.rejected}
        let delegate=PinnedSession(fingerprint:pairing.certificateSha256,host:host)
        let config=URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest=15;config.timeoutIntervalForResource=25
        config.httpShouldSetCookies=false;config.urlCache=nil;config.requestCachePolicy = .reloadIgnoringLocalCacheData
        let session=URLSession(configuration:config,delegate:delegate,delegateQueue:nil)
        defer{session.invalidateAndCancel()}
        var request=URLRequest(url:url);request.httpMethod="POST";request.httpBody=raw
        request.setValue("Bearer "+pairing.token,forHTTPHeaderField:"Authorization")
        request.setValue("application/json",forHTTPHeaderField:"Content-Type")
        let (bytes,response)=try await session.bytes(for:request)
        guard (response as? HTTPURLResponse)?.statusCode==200 else{throw PreviewError.rejected}
        var reply=Data()
        for try await byte in bytes {guard reply.count<4096 else{throw PreviewError.rejected};reply.append(byte)}
        guard let ack=try JSONSerialization.jsonObject(with:reply) as? [String:Any],
              Set(ack.keys)==Set(["sha256","retained"]),ack["sha256"] as? String==hash(raw),
              ack["retained"] as? Int==packet.entries.count else{throw PreviewError.rejected}
    }
}
enum BackgroundRetry {
    static let identifier="com.atlas.sms.preview.ios.retry"
    static func schedule() {
        let request=BGAppRefreshTaskRequest(identifier:identifier);request.earliestBeginDate=Date(timeIntervalSinceNow:15*60)
        try? BGTaskScheduler.shared.submit(request)
    }
    static func cancel(){BGTaskScheduler.shared.cancel(taskRequestWithIdentifier:identifier)}
}
actor MobileBridge {
    static let shared=MobileBridge()
    private var sending=false
    func status()throws->String {
        guard let state=try ProtectedStore.read() else{return "Not paired"}
        return (state.enabled ? "Enabled for selected-message actions" : "Paused") + " · \(state.pending.count) encrypted pending observations"
    }
    func pair(_ data:Data)throws {
        guard try ProtectedStore.read()==nil else{throw PreviewError.rejected}
        try ProtectedStore.write(DeviceState(pairing:Pairing.parse(data),enabled:false,generation:UUID(),pending:[]))
    }
    func setEnabled(_ enabled:Bool)throws {
        guard var state=try ProtectedStore.read() else{throw PreviewError.rejected}
        state.enabled=enabled;state.generation=UUID();try ProtectedStore.write(state)
        if enabled && !state.pending.isEmpty{BackgroundRetry.schedule()}else{BackgroundRetry.cancel()}
    }
    func disconnect()throws {try ProtectedStore.erase();BackgroundRetry.cancel()}
    func capture(sender:String,body:String)async throws->String {
        guard var state=try ProtectedStore.read(),state.enabled else{return "SMS source paused or not paired"}
        guard let observation=try PaymentParser.extract(sender:sender,body:body,rules:state.pairing.rules) else{return "No approved payment observation"}
        guard state.pending.count<500 else{return "Pending archive full; retry existing observations first"}
        state.pending.append(observation);try ProtectedStore.write(state)
        BackgroundRetry.schedule()
        do{try await flush();return "Approved observation recorded; check pending status"}
        catch{return "Approved observation retained securely for retry"}
    }
    func flush()async throws {
        guard !sending,let state=try ProtectedStore.read(),state.enabled,!state.pending.isEmpty else{return}
        sending=true;defer{sending=false}
        let batch=Array(state.pending.prefix(100)),ids=Set(batch.map(\.id))
        do{
            try Task.checkCancellation()
            try await PinnedSession.deliver(state.pairing,Packet(entries:batch))
            guard var current=try ProtectedStore.read(),current.enabled,current.generation==state.generation else{return}
            current.pending.removeAll{ids.contains($0.id)}
            try ProtectedStore.write(current)
            if current.pending.isEmpty{BackgroundRetry.cancel()}else{BackgroundRetry.schedule()}
        }catch{BackgroundRetry.schedule();throw error}
    }
}
