import AppKit
import WebKit
import LocalAuthentication
import CryptoKit
import UniformTypeIdentifiers
import Darwin

final class AtlasApp: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate, WKScriptMessageHandlerWithReply {
    private var window: NSWindow?
    private var web: WKWebView?
    private var server: StaticServer?
    private var store: AtlasVaultStore?
    private var authorized = false
    private var authenticating = false
    private var authContext: LAContext?
    private var generation = 0
    private var sessionActive = true
    private var serverReady = false
    private var observer: NSObjectProtocol?
    private var resumeObserver: NSObjectProtocol?
    private let root = Bundle.main.resourceURL!.appendingPathComponent("web")
    private var publicLinks=Set<String>()
    func applicationDidFinishLaunching(_ notification:Notification) {
        NSApp.setActivationPolicy(.regular)
        let menu=NSMenu(), item=NSMenuItem(), appMenu=NSMenu()
        appMenu.addItem(withTitle:"Quit ATLAS",action:#selector(NSApplication.terminate(_:)),keyEquivalent:"q")
        menu.addItem(item); item.submenu=appMenu; NSApp.mainMenu=menu
        let w=NSWindow(contentRect:NSRect(x:0,y:0,width:1080,height:780),styleMask:[.titled,.closable,.miniaturizable,.resizable],backing:.buffered,defer:false)
        w.title="ATLAS · Private finance preview";w.minSize=NSSize(width:360,height:540);w.center();window=w
        w.sharingType = .none
        let center=NSWorkspace.shared.notificationCenter
        observer=center.addObserver(forName:NSWorkspace.sessionDidResignActiveNotification,object:nil,queue:.main){[weak self]_ in guard let self=self else{return};self.sessionActive=false;self.authorized=false;self.generation+=1;self.authContext?.invalidate();self.authContext=nil;self.authenticating=false;self.window?.orderOut(nil)}
        resumeObserver=center.addObserver(forName:NSWorkspace.sessionDidBecomeActiveNotification,object:nil,queue:.main){[weak self]_ in self?.sessionActive=true;self?.authenticate()}
        authenticate()
    }
    private func fail() {
        authorized=false;window?.orderOut(nil)
        let a=NSAlert();a.messageText="ATLAS preview unavailable";a.informativeText="Owner authentication, secure storage or the reserved local port is unavailable. No existing data was reset. Check the native preview runbook."
        a.runModal();NSApp.terminate(nil)
    }
    private func authenticate() {
        guard !authenticating,sessionActive else{return}
        authenticating=true
        generation+=1
        let attempt=generation,context=LAContext()
        authContext=context
        var error:NSError?
        guard context.canEvaluatePolicy(.deviceOwnerAuthentication,error:&error) else{authenticating=false;fail();return}
        context.evaluatePolicy(.deviceOwnerAuthentication,localizedReason:"Open the local ATLAS private finance preview"){[weak self] ok,_ in
            DispatchQueue.main.async{
                guard let self=self,self.generation==attempt,self.sessionActive else{return};self.authenticating=false;self.authContext=nil
                guard ok else{self.fail();return}
                self.authorized=true
                if self.web != nil {self.window?.makeKeyAndOrderFront(nil);NSApp.activate(ignoringOtherApps:true);return}
                if self.server != nil {if self.serverReady {self.openWeb()};return}
                self.start()
            }
        }
    }
    private func start() {
        do{
            let data=try Data(contentsOf:Bundle.main.resourceURL!.appendingPathComponent("public-links.json"))
            guard data.count<=100000,let links=try JSONSerialization.jsonObject(with:data) as? [String],!links.isEmpty,links.count<=500,links.allSatisfy({$0.hasPrefix("https://") && $0.count<2048}) else {throw VaultFailure.rejected}
            publicLinks=Set(links)
            let support=try FileManager.default.url(for:.applicationSupportDirectory,in:.userDomainMask,appropriateFor:nil,create:true)
            store=try AtlasVaultStore(root:support.appendingPathComponent("ATLAS-Native-Vault-v1",isDirectory:true))
            let s=try StaticServer(root:root);server=s
            s.start{[weak self] ok in DispatchQueue.main.async{guard let self=self else{return};if ok {self.serverReady=true;self.openWeb()}else{self.fail()}}}
        }catch{fail()}
    }
    private func openWeb(){
        guard authorized,sessionActive,serverReady,web==nil else{return}
        let config=WKWebViewConfiguration()
        // All finance persistence goes through the opaque envelope bridge.
        // Nonpersistent WebKit store keeps ordinary browser data ephemeral.
        config.websiteDataStore = .nonPersistent()
        let controller=config.userContentController
        controller.addScriptMessageHandler(self,contentWorld:.page,name:"atlasVault")
        controller.addUserScript(WKUserScript(source:"Object.defineProperty(window,'__ATLAS_NATIVE__',{value:true,writable:false,configurable:false});",injectionTime:.atDocumentStart,forMainFrameOnly:true))
        config.preferences.javaScriptCanOpenWindowsAutomatically=false
        let view=WKWebView(frame:.zero,configuration:config);view.navigationDelegate=self;view.uiDelegate=self
        web=view;window?.contentView=view
        view.load(URLRequest(url:URL(string:StaticServer.origin+"/private-finance.html")!,cachePolicy:.reloadIgnoringLocalCacheData))
        window?.makeKeyAndOrderFront(nil);NSApp.activate(ignoringOtherApps:true)
    }
    private func trusted(_ frame:WKFrameInfo)->Bool{
        let o=frame.securityOrigin
        return authorized && frame.isMainFrame && o.protocol=="http" && o.host=="127.0.0.1" && o.port==Int(StaticServer.port)
    }
    func userContentController(_ userContentController:WKUserContentController,didReceive message:WKScriptMessage,replyHandler:@escaping(Any?,String?)->Void){
        guard trusted(message.frameInfo),message.name=="atlasVault",let store=store,let body=message.body as? [String:Any],let op=body["op"] as? String else{replyHandler(nil,"Native storage unavailable");return}
        do {
            if op=="list",Set(body.keys)==Set(["op"]){replyHandler(try store.profiles(),nil);return}
            guard let id=body["profile"] as? String,validProfile(id) else{throw VaultFailure.rejected}
            if op=="read",Set(body.keys)==Set(["op","profile"]){replyHandler(try store.read(id) as Any? ?? NSNull(),nil);return}
            if op=="replace",Set(body.keys)==Set(["op","profile","expected","next"]){
                func field(_ key:String)throws->String?{if body[key] is NSNull{return nil};guard let s=body[key] as? String else{throw VaultFailure.rejected};return s}
                try store.replace(id,expected:field("expected"),next:field("next"));replyHandler(true,nil);return
            }
            throw VaultFailure.rejected
        }catch{replyHandler(nil,"Native encrypted operation rejected")}
    }
    func webView(_ webView:WKWebView,decidePolicyFor action:WKNavigationAction,decisionHandler:@escaping(WKNavigationActionPolicy)->Void){
        guard authorized,let url=action.request.url else{decisionHandler(.cancel);return}
        if url.absoluteString==StaticServer.origin+"/private-finance.html" && action.targetFrame?.isMainFrame==true {decisionHandler(.allow);return}
        if action.shouldPerformDownload && trusted(action.sourceFrame) && url.absoluteString.hasPrefix("blob:"+StaticServer.origin+"/"){decisionHandler(.download);return}
        // No external navigation in the WebView. The owner may explicitly open
        // official references using their usual browser, not an automatic request.
        if trusted(action.sourceFrame),action.navigationType == .linkActivated,url.user==nil,url.password==nil,
           publicLinks.contains(url.absoluteString) || url.absoluteString=="http://127.0.0.1:5173/" {
            let alert=NSAlert();alert.messageText="Open destination outside the private workspace?";alert.informativeText=url.scheme=="http" ? "The existing research terminal must be running locally. No private ledger data is sent." : "Your browser will contact the selected public website. No private ledger data is included."
            alert.addButton(withTitle:"Open in browser");alert.addButton(withTitle:"Cancel")
            if alert.runModal() == .alertFirstButtonReturn{NSWorkspace.shared.open(url)}
        }
        decisionHandler(.cancel)
    }
    func webView(_ webView:WKWebView,navigationAction:WKNavigationAction,didBecome download:WKDownload){download.delegate=self}
    func download(_ download:WKDownload,decideDestinationUsing response:URLResponse,suggestedFilename:String,completionHandler:@escaping(URL?)->Void){
        guard authorized,suggestedFilename.hasSuffix(".atlas") else{completionHandler(nil);return}
        let panel=NSSavePanel();panel.nameFieldStringValue="atlas-encrypted-backup.atlas";panel.allowedContentTypes=[UTType(filenameExtension:"atlas") ?? .data]
        panel.begin{result in completionHandler(result == .OK ? panel.url : nil)}
    }
    func webView(_ webView:WKWebView,runOpenPanelWith parameters:WKOpenPanelParameters,initiatedByFrame frame:WKFrameInfo,completionHandler:@escaping([URL]?)->Void){
        guard trusted(frame) else{completionHandler(nil);return}
        let panel=NSOpenPanel();panel.canChooseDirectories=false;panel.canChooseFiles=true;panel.allowsMultipleSelection=parameters.allowsMultipleSelection
        panel.allowedContentTypes=[UTType(filenameExtension:"atlas") ?? .data,.json,.commaSeparatedText]
        panel.begin{result in completionHandler(result == .OK ? panel.urls : nil)}
    }
    func webView(_ webView:WKWebView,runJavaScriptConfirmPanelWithMessage message:String,initiatedByFrame frame:WKFrameInfo,completionHandler:@escaping(Bool)->Void){
        guard trusted(frame) else{completionHandler(false);return}
        let a=NSAlert();a.messageText="Confirm local action";a.informativeText=message;a.addButton(withTitle:"Confirm");a.addButton(withTitle:"Cancel");completionHandler(a.runModal() == .alertFirstButtonReturn)
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication)->Bool{true}
    func applicationShouldTerminate(_ sender:NSApplication)->NSApplication.TerminateReply{
        if !authorized || web==nil{return .terminateNow}
        let a=NSAlert();a.messageText="Quit ATLAS?";a.informativeText="Finish encrypted saving or export a portable backup before quitting. Unsaved changes may be lost."
        a.addButton(withTitle:"Quit");a.addButton(withTitle:"Cancel");return a.runModal() == .alertFirstButtonReturn ? .terminateNow:.terminateCancel
    }
    func applicationWillTerminate(_ notification:Notification){server?.stop();web?.configuration.userContentController.removeScriptMessageHandler(forName:"atlasVault",contentWorld:.page)}
}

func selfTest() throws {
    let root=FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    defer{try? FileManager.default.removeItem(at:root)}
    let key=SymmetricKey(size:.bits256),raw="{\"version\":1,\"salt\":\"AAAAAAAAAAAAAAAAAAAAAA==\",\"iv\":\"AAAAAAAAAAAAAAAA\",\"ciphertext\":\"AAAAAAAAAAAAAAAAAAAAAA==\"}"
    do {
        let s=try AtlasVaultStore(root:root,syntheticKey:key)
        try s.replace("default",expected:nil,next:raw)
        guard try s.read("default")==raw,try s.profiles()==["default"] else{throw VaultFailure.rejected}
        do{try s.replace("default",expected:nil,next:raw);fatalError("CAS accepted")}catch{}
        do{_ = try AtlasVaultStore(root:root,syntheticKey:key);fatalError("Second instance accepted")}catch{}
        do{try s.replace("default",expected:raw,next:"{}");fatalError("Invalid envelope accepted")}catch{}
        let other="00000000-0000-4000-8000-000000000001"
        let target=root.appendingPathComponent(other+".sealed")
        try FileManager.default.copyItem(at:root.appendingPathComponent("default.sealed"),to:target)
        do{_ = try s.read(other);fatalError("Cross-profile ciphertext accepted")}catch{}
        try FileManager.default.removeItem(at:target)
        try FileManager.default.createSymbolicLink(at:target,withDestinationURL:root.appendingPathComponent("default.sealed"))
        do{_ = try s.read(other);fatalError("Symlink accepted")}catch{}
        try FileManager.default.removeItem(at:target)
    }
    do {
        let wrong=try AtlasVaultStore(root:root,syntheticKey:SymmetricKey(size:.bits256))
        do{_ = try wrong.read("default");fatalError("Wrong key accepted")}catch{}
    }
    let s=try AtlasVaultStore(root:root,syntheticKey:key)
    guard try s.read("default")==raw else{throw VaultFailure.rejected}
    try s.replace("default",expected:raw,next:nil)
    guard try s.read("default")==nil else{throw VaultFailure.rejected}
    try syntheticHTTPProbe(root:Bundle.main.resourceURL!.appendingPathComponent("web"))
    print("Native synthetic storage and loopback HTTP self-test passed")
}
umask(0o077)
if CommandLine.arguments==[CommandLine.arguments[0],"--synthetic-self-test"] {
    do{try selfTest();exit(0)}catch{fputs("Native self-test rejected\n",stderr);exit(1)}
}
let application=NSApplication.shared
let delegate=AtlasApp()
application.delegate=delegate
application.run()
