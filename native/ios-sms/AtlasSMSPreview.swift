import SwiftUI
import AppIntents
import UniformTypeIdentifiers
import BackgroundTasks
import UIKit

struct CaptureSelectedPayment: AppIntent {
    static var title: LocalizedStringResource = "Capture approved payment notice"
    static var description = IntentDescription("Use only with your explicitly selected test payment message. No SMS inbox access.")
    static var openAppWhenRun = false
    @Parameter(title:"Approved sender") var sender:String
    @Parameter(title:"Selected message text") var message:String
    func perform()async throws->some IntentResult & ReturnsValue<String> {
        do {
            let result=try await MobileBridge.shared.capture(sender:sender,body:message)
            return .result(value:result)
        } catch { return .result(value:"Payment observation unavailable; existing archive retained") }
    }
}
final class PreviewDelegate:NSObject,UIApplicationDelegate {
    func application(_ application:UIApplication,didFinishLaunchingWithOptions launchOptions:[UIApplication.LaunchOptionsKey:Any]?=nil)->Bool {
        BGTaskScheduler.shared.register(forTaskWithIdentifier:BackgroundRetry.identifier,using:nil){task in
            guard let refresh=task as? BGAppRefreshTask else{task.setTaskCompleted(success:false);return}
            let worker=Task {
                do{try await MobileBridge.shared.flush();refresh.setTaskCompleted(success:true)}
                catch{refresh.setTaskCompleted(success:false)}
            }
            refresh.expirationHandler={worker.cancel()}
        }
        return true
    }
}
@main struct AtlasSMSPreview:App {
    @UIApplicationDelegateAdaptor(PreviewDelegate.self) var delegate
    var body:some Scene { WindowGroup { ConnectionView() } }
}
struct ConnectionView:View {
    @State private var status="Not paired"
    @State private var notice=""
    @State private var consent=false
    @State private var importing=false
    @State private var removing=false
    var body:some View {
        NavigationStack {
            ScrollView {
                VStack(alignment:.leading,spacing:18) {
                    Text("ATLAS · SMS connection").font(.largeTitle.bold())
                    Text("Test-device preview only. This app has no access to the Messages inbox. A user-created Shortcuts automation passes one selected message. Only an exact approved payment observation is retained and sent to your private TLS receiver.").font(.body)
                    Text(status).font(.headline)
                    Button("Import private pairing file"){importing=true}
                    Toggle("I authorize selected synthetic/test payment messages only",isOn:$consent)
                    Button("Enable selected-message capture"){Task{await perform{try await MobileBridge.shared.setEnabled(true)}}}.disabled(!consent)
                    Button("Pause SMS collection"){consent=false;Task{await perform{try await MobileBridge.shared.setEnabled(false)}}}
                    Button("Retry encrypted pending observations"){Task{await perform{try await MobileBridge.shared.flush()}}}
                    Button("Disconnect and erase device configuration",role:.destructive){removing=true}
                    Text("Create a personal Message automation for an approved sender in Shortcuts. If that iOS version exposes the selected message text, pass it and the exact approved sender to the Capture approved payment notice action. No historical SMS reading; the OS controls automation and retry timing.").font(.footnote).foregroundStyle(.secondary)
                    if !notice.isEmpty {Text(notice).font(.footnote)}
                }.padding()
            }
            .fileImporter(isPresented:$importing,allowedContentTypes:[.json],allowsMultipleSelection:false){result in
                Task {
                    do {
                        guard let url=try result.get().first,url.startAccessingSecurityScopedResource() else{throw PreviewError.rejected}
                        defer{url.stopAccessingSecurityScopedResource()}
                        let size=(try url.resourceValues(forKeys:[.fileSizeKey])).fileSize ?? 0
                        guard (1...64000).contains(size) else{throw PreviewError.rejected}
                        try await MobileBridge.shared.pair(Data(contentsOf:url))
                        consent=false;notice="Pairing imported; consent required."
                    }catch{notice="Pairing rejected; no private configuration displayed."}
                    await refresh()
                }
            }
            .confirmationDialog("Disconnect SMS?",isPresented:$removing,titleVisibility:.visible){
                Button("Erase local pairing and unsent observations",role:.destructive){consent=false;Task{await perform{try await MobileBridge.shared.disconnect()}}}
            }message:{Text("Archived ATLAS records remain. Rotate the receiver capability on your computer too.")}
            .task{await refresh()}
        }
    }
    @MainActor private func refresh()async {
        do{status=try await MobileBridge.shared.status()}catch{status="Encrypted state unavailable; no collection performed"}
    }
    @MainActor private func perform(_ action:()async throws->Void)async {
        do{try await action();notice=""}catch{notice="Operation unavailable; existing encrypted records retained."}
        await refresh()
    }
}
