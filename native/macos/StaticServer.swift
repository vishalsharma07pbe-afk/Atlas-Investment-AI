import Foundation
import Network

final class StaticServer {
    static let port: UInt16 = 5182
    static let origin = "http://127.0.0.1:5182"
    private let listener: NWListener
    private let queue = DispatchQueue(label:"atlas.static.server")
    private let assets: [String: (Data, String)]
    init(root: URL) throws {
        let fm = FileManager.default
        guard Set(try fm.contentsOfDirectory(atPath: root.path)) == Set(["private-finance.html","assets"]) else { throw VaultFailure.rejected }
        let html = try Data(contentsOf: root.appendingPathComponent("private-finance.html"))
        guard let text = String(data:html,encoding:.utf8), text.contains("connect-src 'none'"), text.contains("atlas-private-compartment"),
              !text.contains("atlas-private-local-ai") else { throw VaultFailure.rejected }
        var entries: [String: (Data,String)] = ["/private-finance.html":(html,"text/html; charset=utf-8")]
        let folder = root.appendingPathComponent("assets")
        for file in try fm.contentsOfDirectory(atPath:folder.path) {
            guard file.range(of:"^[-A-Za-z0-9_]+\\.(js|css)$",options:.regularExpression) != nil else { throw VaultFailure.rejected }
            let bytes = try Data(contentsOf:folder.appendingPathComponent(file))
            guard bytes.count <= 20_000_000 else { throw VaultFailure.rejected }
            entries["/assets/"+file] = (bytes,file.hasSuffix(".js") ? "text/javascript; charset=utf-8" : "text/css; charset=utf-8")
        }
        guard entries.count > 1 else { throw VaultFailure.rejected }
        assets = entries
        let params = NWParameters.tcp
        params.requiredLocalEndpoint = .hostPort(host:"127.0.0.1",port:NWEndpoint.Port(rawValue:Self.port)!)
        params.allowLocalEndpointReuse = false
        listener = try NWListener(using:params)
    }
    func start(ready: @escaping (Bool)->Void) {
        listener.stateUpdateHandler = { state in
            switch state { case .ready: ready(true); case .failed: ready(false); default: break }
        }
        listener.newConnectionHandler = { [weak self] conn in self?.handle(conn) }
        listener.start(queue:queue)
    }
    func stop(){ listener.cancel() }
    private func handle(_ connection: NWConnection) {
        connection.start(queue:queue)
        queue.asyncAfter(deadline:.now()+5){connection.cancel()}
        read(connection,Data())
    }
    private func read(_ c:NWConnection,_ pending:Data) {
        c.receive(minimumIncompleteLength:1,maximumLength:8192){[weak self] bytes,_,complete,error in
            guard let self = self,error == nil else {c.cancel();return}
            let data = pending + (bytes ?? Data())
            guard data.count <= 8192 else {self.respond(c,400,Data(),"text/plain");return}
            if let separator = data.range(of:Data("\r\n\r\n".utf8)) {
                let header = data[..<separator.lowerBound]
                guard separator.upperBound == data.endIndex, let raw = String(data:header,encoding:.utf8) else {self.respond(c,400,Data(),"text/plain");return}
                self.request(c,raw)
            } else if !complete {self.read(c,data)} else {c.cancel()}
        }
    }
    private func request(_ c:NWConnection,_ raw:String) {
        let lines=raw.components(separatedBy:"\r\n")
        let first=lines.first?.split(separator:" ",omittingEmptySubsequences:false) ?? []
        let hosts=lines.dropFirst().filter{$0.lowercased().hasPrefix("host:")}
        guard first.count==3,first[0]=="GET",first[2]=="HTTP/1.1",hosts.count==1,
              hosts[0].lowercased().replacingOccurrences(of:" ",with:"")=="host:127.0.0.1:5182",
              !lines.dropFirst().contains(where:{$0.lowercased().hasPrefix("content-length:") || $0.lowercased().hasPrefix("transfer-encoding:")}) else {respond(c,400,Data(),"text/plain");return}
        guard let (data,mime)=assets[String(first[1])] else {respond(c,404,Data(),"text/plain");return}
        respond(c,200,data,mime)
    }
    private func respond(_ c:NWConnection,_ status:Int,_ body:Data,_ mime:String) {
        let label=status==200 ? "OK" : status==404 ? "Not Found" : "Bad Request"
        let headers=[
            "HTTP/1.1 \(status) \(label)","Content-Type: \(mime)","Content-Length: \(body.count)","Connection: close",
            "Cache-Control: no-store","Referrer-Policy: no-referrer","X-Content-Type-Options: nosniff","Cross-Origin-Opener-Policy: same-origin","Cross-Origin-Resource-Policy: same-origin",
            "Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'none'; img-src data:; font-src 'none'; frame-src 'none'; worker-src 'none'; media-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
        ].joined(separator:"\r\n")+"\r\n\r\n"
        c.send(content:Data(headers.utf8)+body,completion:.contentProcessed{_ in c.cancel()})
    }
}
