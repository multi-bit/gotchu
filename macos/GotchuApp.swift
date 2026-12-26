import AppKit
import AVFoundation
import CoreText
import SwiftUI
import WebKit

@main
struct GotchuApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) var appDelegate

    var body: some Scene {
        WindowGroup("Gotchu") {
            ContentView()
                .frame(minWidth: 1000, minHeight: 720)
        }
        .defaultSize(width: 1120, height: 760)
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    func applicationDidFinishLaunching(_ notification: Notification) {
        FontBook.register()
        NSApp.appearance = NSAppearance(named: .aqua)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        true
    }

    func applicationWillTerminate(_ notification: Notification) {
        SessionController.shared.stop(reason: "app closed")
    }
}

enum FontBook {
    static func register() {
        for name in ["Barlow-Regular", "Barlow-Medium", "Barlow-SemiBold", "Barlow-Bold"] {
            guard let url = Bundle.main.url(forResource: name, withExtension: "ttf") else { continue }
            CTFontManagerRegisterFontsForURL(url as CFURL, .process, nil)
        }
    }
}

enum GotchuTheme {
    static let bg = Color(red: 0.867, green: 0.882, blue: 0.875)
    static let ink = Color(red: 0.110, green: 0.141, blue: 0.133)
    static let muted = Color(red: 0.278, green: 0.322, blue: 0.306)
    static let line = Color(red: 0.765, green: 0.788, blue: 0.776)
    static let card = Color(red: 0.941, green: 0.953, blue: 0.945)
    static let field = Color(red: 0.969, green: 0.976, blue: 0.973)
    static let well = Color(red: 0.725, green: 0.753, blue: 0.737)
    static let on = Color(red: 0.071, green: 0.631, blue: 0.314)
    static let warn = Color(red: 0.627, green: 0.227, blue: 0.047)
    static let live = Color(red: 0.243, green: 0.878, blue: 0.498)
    static let ring = Color(red: 1.0, green: 0.725, blue: 0.220)
}

enum Screen: String, CaseIterable {
    case home = "Home"
    case setup = "Setup"
    case business = "Business"
    case ai = "AI"
    case calls = "Calls"
    case whatsapp = "WhatsApp"

    var symbol: String {
        switch self {
        case .home: return "house"
        case .setup: return "checklist"
        case .business: return "storefront"
        case .ai: return "waveform"
        case .calls: return "phone"
        case .whatsapp: return "message"
        }
    }
}

enum CallPath: String, CaseIterable {
    case phone = "Phone"
    case whatsapp = "WhatsApp"
    case both = "Both"
}

struct SetupStatus {
    var business = "Not loaded"
    var apiKeyPresent = false
    var blackholeReady = false
    var chromePresent = false
    var audioOutput = ""
    var audioInput = ""
    var error = ""
}

struct CallRow: Identifiable {
    let id: Int
    let path: String
    let status: String
    let startedAt: String
    let endedAt: String
    let note: String
}

struct PlanRow: Identifiable, Equatable {
    let id = UUID()
    var name: String
    var price: String
}

@MainActor
final class SessionController: ObservableObject {
    static let shared = SessionController()

    @Published var screen: Screen = .home
    @Published var path: CallPath = .both
    @Published var businessName = ""
    @Published var greeting = ""
    @Published var hours = ""
    @Published var services = ""
    @Published var neverGuess = ""
    @Published var knowledge = ""
    @Published var plans: [PlanRow] = []
    @Published var advanced = false
    @Published var businessSaved = false
    @Published var informed = false
    @Published var iphoneReady = false
    @Published var running = false
    @Published var wantedOn = false
    @Published var stopAfterCall = false
    @Published var callPhase = "idle"
    @Published var status = "Receptionist off"
    @Published var hint = "Ready. Callers will be told this is an AI test"
    @Published var setup = SetupStatus()
    @Published var calls: [CallRow] = []
    @Published var callFilter = "All"
    @Published var whatsappLoggedIn = false
    @Published var whatsappLoginText = "Checking WhatsApp login…"
    @Published var micAllowed = false
    @Published var phoneAllowed = false
    @Published var screenAllowed = false

    @Published var provider = "Gemini"
    @Published var model = "gemini-live-1"
    @Published var voice = "Kore"
    @Published var language = "Auto"
    @Published var draftProvider = "Gemini"
    @Published var draftModel = "gemini-live-1"
    @Published var draftVoice = "Kore"
    @Published var draftLanguage = "Auto"
    @Published var keyPresent = false
    @Published var keyLast4 = ""
    @Published var keyStatus = "missing"
    @Published var typedKey = ""
    @Published var replacingKey = false
    @Published var removingKey = false
    @Published var aiMessage = ""
    @Published var aiGood = false
    @Published var testingKey = false
    private var aiDraftReady = false

    private var process: Process?
    private var callId: Int?
    private var outputHandle: FileHandle?
    private weak var whatsappView: WKWebView?
    private var loginTimer: Timer?
    private var startedOnce = false

    var projectRoot: URL {
        if let stored = Bundle.main.object(forInfoDictionaryKey: "GotchuProjectRoot") as? String,
           !stored.isEmpty {
            return URL(fileURLWithPath: stored)
        }
        return URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
    }

    var pythonPath: String {
        projectRoot.appendingPathComponent(".venv/bin/python").path
    }

    var setupStepsLeft: Int {
        setupTasks.filter { !$0.done }.count
    }

    var canTurnOn: Bool {
        turnOnBlocker.isEmpty
    }

    var turnOnBlocker: String {
        let left = setupTasks.filter { !$0.done }
        if left.count == 1 && left[0].id == "told" {
            return "Confirm the AI notice in Setup first"
        }
        let rest = left.filter { $0.id != "key" && $0.id != "provider" }
        if !rest.isEmpty {
            return rest.count == 1 ? "1 setup step left" : "\(rest.count) setup steps left"
        }
        if draftProvider.isEmpty && provider.isEmpty {
            return "Choose an AI provider"
        }
        if !keyPresent {
            return "Add an AI key to turn the receptionist on"
        }
        if keyStatus == "bad" {
            return "The AI key is not working"
        }
        if provider != "Gemini" {
            return "Calls with \(provider) come next. Choose Gemini for now"
        }
        if path != .phone && !whatsappLoggedIn {
            return "WhatsApp is not logged in"
        }
        return ""
    }

    var headline: String {
        if callPhase == "live" { return "Live" }
        if callPhase == "ringing" { return "Ringing" }
        return running ? "Receptionist on" : "Receptionist off"
    }

    struct SetupTask: Identifiable {
        let id: String
        let label: String
        let why: String
        let button: String
        let done: Bool
        let tick: Bool
    }

    var setupTasks: [SetupTask] {
        [
            SetupTask(id: "mic", label: "Microphone allowed", why: "Let Gotchu hear the call.", button: "Open settings", done: micAllowed, tick: false),
            SetupTask(id: "phone", label: "Phone access allowed", why: "Let Gotchu answer calls on this Mac.", button: "Open settings", done: phoneAllowed, tick: false),
            SetupTask(id: "screen", label: "Screen access allowed", why: "Let Gotchu see when a call is ringing.", button: "Open settings", done: screenAllowed, tick: false),
            SetupTask(id: "sound", label: "BlackHole ready", why: "It carries sound between the call and the AI.", button: "Fix", done: setup.blackholeReady, tick: false),
            SetupTask(id: "iphone", label: "iPhone nearby, Calls on Other Devices on", why: "Keep your iPhone close and turn this on in its settings.", button: "Open settings", done: iphoneReady, tick: false),
            SetupTask(id: "wa", label: "WhatsApp logged in", why: "Only needed for WhatsApp calls. Scan the QR code to log in.", button: "Fix", done: whatsappLoggedIn, tick: false),
            SetupTask(id: "provider", label: "AI provider selected", why: "Choose who runs the voice, such as Gemini.", button: "Fix", done: !provider.isEmpty, tick: false),
            SetupTask(id: "key", label: "AI key saved", why: "Paste the key from your AI account.", button: "Fix", done: keyPresent && keyStatus != "bad", tick: false),
            SetupTask(id: "told", label: "Callers will be told this is an AI test", why: "Needed before you can turn the receptionist on.", button: "", done: informed, tick: true),
        ]
    }

    func attachWhatsApp(_ view: WKWebView) {
        whatsappView = view
        startLoginWatch()
        checkWhatsAppLogin()
    }

    func startLoginWatch() {
        loginTimer?.invalidate()
        loginTimer = Timer.scheduledTimer(withTimeInterval: 2.0, repeats: true) { [weak self] _ in
            Task { @MainActor in
                self?.checkWhatsAppLogin()
            }
        }
    }

    func checkWhatsAppLogin() {
        guard let view = whatsappView else { return }
        let script = """
        (() => {
          const text = (document.body && document.body.innerText) ? document.body.innerText : '';
          const lower = text.toLowerCase();
          if (lower.includes('scan to log in') || lower.includes('log in with phone number') || lower.includes('link with phone number') || lower.includes('scan the qr code')) {
            return 'logged_out';
          }
          if (lower.includes('search or start a new chat') || lower.includes('keep your phone connected')) {
            return 'logged_in';
          }
          if (document.querySelector('#pane-side') || document.querySelector('[data-testid="chat-list"]')) {
            return 'logged_in';
          }
          return 'checking';
        })()
        """
        view.evaluateJavaScript(script) { [weak self] result, _ in
            DispatchQueue.main.async {
                let state = result as? String ?? "checking"
                if state == "logged_in" {
                    self?.whatsappLoggedIn = true
                    self?.whatsappLoginText = "Logged in"
                } else if state == "logged_out" {
                    let wasOn = self?.running == true && self?.path != .phone
                    self?.whatsappLoggedIn = false
                    self?.whatsappLoginText = "Scan QR to log in"
                    if wasOn {
                        self?.stop(reason: "WhatsApp logged out")
                        self?.hint = "WhatsApp logged out. Receptionist is off."
                    }
                } else {
                    self?.whatsappLoginText = "Checking WhatsApp login…"
                }
                self?.refreshHint()
            }
        }
    }

    func logoutWhatsApp() {
        let store = WKWebsiteDataStore.default()
        store.fetchDataRecords(ofTypes: WKWebsiteDataStore.allWebsiteDataTypes()) { records in
            let targets = records.filter { $0.displayName.contains("whatsapp") }
            store.removeData(ofTypes: WKWebsiteDataStore.allWebsiteDataTypes(), for: targets) {
                DispatchQueue.main.async {
                    self.whatsappView?.reload()
                    self.whatsappLoggedIn = false
                    self.whatsappLoginText = "Scan QR to log in"
                }
            }
        }
    }

    func refresh() {
        requestMic()
        readPermissions()
        checkWhatsAppLogin()
        if let payload = runBridge(["setup-check"]) {
            setup.business = payload["business"] as? String ?? ""
            setup.apiKeyPresent = payload["api_key_present"] as? Bool ?? false
            setup.blackholeReady = payload["blackhole_ready"] as? Bool ?? false
            setup.chromePresent = payload["chrome_present"] as? Bool ?? false
            if let audio = payload["audio"] as? [String: Any] {
                setup.audioOutput = audio["output"] as? String ?? ""
                setup.audioInput = audio["input"] as? String ?? ""
            }
            setup.error = payload["error"] as? String ?? ""
            if let ai = payload["ai"] as? [String: Any] {
                applyAI(ai)
            }
        }
        if let payload = runBridge(["get-profile"]) {
            businessName = payload["business_name"] as? String ?? businessName
            greeting = payload["greeting"] as? String ?? greeting
            knowledge = payload["knowledge_text"] as? String ?? knowledge
            hours = payload["hours"] as? String ?? hours
            services = payload["services"] as? String ?? services
            neverGuess = payload["never_guess"] as? String ?? neverGuess
            if let rows = payload["plans"] as? [[String: Any]] {
                plans = rows.map { PlanRow(name: $0["name"] as? String ?? "", price: $0["price"] as? String ?? "") }
            }
        }
        reloadCalls()
        if !startedOnce {
            startedOnce = true
            if setupStepsLeft > 0 {
                screen = .setup
            }
        }
        refreshHint()
    }

    func saveProfile() {
        let payload: [String: Any] = [
            "business_name": businessName,
            "greeting": greeting,
            "knowledge_text": knowledge,
            "hours": hours,
            "services": services,
            "never_guess": neverGuess,
            "plans": plans.map { ["name": $0.name, "price": $0.price] },
            "advanced": advanced,
        ]
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("gotchu-business.json")
        do {
            let data = try JSONSerialization.data(withJSONObject: payload)
            try data.write(to: url)
        } catch {
            hint = "Could not save business facts."
            return
        }
        if let saved = runBridge(["save-business", "--file", url.path]), saved["ok"] as? Bool == true {
            knowledge = saved["knowledge_text"] as? String ?? knowledge
            businessSaved = true
            hint = "Business facts saved."
        } else {
            businessSaved = false
            hint = "Could not save business facts."
        }
    }

    func saveAI() {
        if running && draftProvider != provider {
            aiGood = false
            aiMessage = "Turn the receptionist off before changing provider."
            return
        }
        if !typedKey.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || replacingKey || !keyPresent {
            testKey { [weak self] ok in
                guard let self else { return }
                if ok {
                    self.commitKeyAndChoice()
                } else if self.keyPresent && !self.replacingKey {
                    self.aiGood = false
                    self.aiMessage = "The new key did not work, so the old key is still in use."
                }
            }
            return
        }
        commitChoice()
    }

    func testKey(then: ((Bool) -> Void)? = nil) {
        if testingKey { return }
        let typed = typedKey.trimmingCharacters(in: .whitespacesAndNewlines)
        if draftProvider.isEmpty {
            aiGood = false
            aiMessage = "Choose a provider first."
            then?(false)
            return
        }
        if typed.isEmpty && (!keyPresent || replacingKey) {
            aiGood = false
            aiMessage = "Paste your \(draftProvider) key first."
            then?(false)
            return
        }
        testingKey = true
        aiMessage = ""
        var args = ["test-key", "--provider", draftProvider]
        if !typed.isEmpty {
            guard let keyURL = writeSecretFile(typed) else {
                testingKey = false
                aiGood = false
                aiMessage = "Could not test this key."
                then?(false)
                return
            }
            args += ["--key-file", keyURL.path]
        }
        let python = pythonPath
        let root = projectRoot
        DispatchQueue.global(qos: .userInitiated).async {
            let payload = Self.runBridge(args, python: python, root: root)
            DispatchQueue.main.async {
                self.testingKey = false
                let ok = payload?["ok"] as? Bool ?? false
                self.aiGood = ok
                self.aiMessage = payload?["message"] as? String ?? (ok ? "This key works." : "This key did not work.")
                if typed.isEmpty, let ai = payload?["ai"] as? [String: Any] {
                    self.applyAI(ai)
                }
                then?(ok)
            }
        }
    }

    func removeKey() {
        if let payload = runBridge(["remove-key", "--provider", draftProvider]), payload["ok"] as? Bool == true {
            typedKey = ""
            replacingKey = false
            removingKey = false
            if let ai = payload["ai"] as? [String: Any] {
                applyAI(ai)
            }
            aiMessage = "Key removed."
            aiGood = false
            refreshHint()
        }
    }

    func turnOn() {
        refresh()
        guard !running else { return }
        let blocker = turnOnBlocker
        guard blocker.isEmpty else {
            hint = blocker
            if setupStepsLeft > 0 { screen = setupStepsLeft > 0 && !informed ? .setup : screen }
            return
        }
        saveProfile()
        let sessionPath = path == .whatsapp ? "whatsapp" : "phone"
        start(path: sessionPath)
    }

    func start(path: String) {
        guard !running else { return }
        guard informed else {
            hint = "Confirm the AI notice in Setup first"
            screen = .setup
            return
        }
        guard keyPresent else {
            hint = "Add an AI key to turn the receptionist on"
            screen = .ai
            return
        }
        guard setup.blackholeReady else {
            hint = "BlackHole 2ch and BlackHole 16ch must be ready first."
            screen = .setup
            return
        }
        if path == "whatsapp" && !whatsappLoggedIn {
            hint = "WhatsApp is not logged in. Scan the QR code first."
            screen = .whatsapp
            return
        }
        guard let started = runBridge(["start-call", "--path", path]),
              let newId = started["id"] as? Int,
              let configDir = started["config_dir"] as? String else {
            hint = "Could not create the call record."
            return
        }
        guard let routed = runBridge(["route-call-audio"]), routed["ok"] as? Bool == true else {
            _ = runBridge(["finish-call", "--id", String(newId), "--status", "failed", "--note", "audio route failed"])
            hint = "Could not switch Mac audio for the call."
            return
        }

        let task = Process()
        task.executableURL = URL(fileURLWithPath: pythonPath)
        var arguments = ["-u", "voice_session.py", "--standby", "--caller-informed"]
        if path == "whatsapp" {
            arguments.append("--whatsapp-web")
        } else {
            arguments.append(contentsOf: ["--auto-answer", "--auto-hangup"])
        }
        task.arguments = arguments
        task.currentDirectoryURL = projectRoot
        var environment = ProcessInfo.processInfo.environment
        environment["GOTCHU_CONFIG_DIR"] = configDir
        environment["AI_CALLER_CONFIG_DIR"] = configDir
        environment["AI_PROVIDER"] = provider.lowercased()
        environment["GEMINI_LIVE_MODEL"] = model
        environment["GEMINI_VOICE"] = voice
        environment["AI_LANGUAGE"] = language
        environment["PYTHONUNBUFFERED"] = "1"
        task.environment = environment

        let pipe = Pipe()
        task.standardOutput = pipe
        task.standardError = pipe
        outputHandle = pipe.fileHandleForReading
        outputHandle?.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            guard !data.isEmpty, let text = String(data: data, encoding: .utf8) else { return }
            DispatchQueue.main.async {
                self?.noteSessionText(text)
            }
        }
        task.terminationHandler = { [weak self] finished in
            DispatchQueue.main.async {
                self?.sessionEnded(code: finished.terminationStatus)
            }
        }

        do {
            try task.run()
        } catch {
            _ = runBridge(["restore-audio"])
            _ = runBridge(["finish-call", "--id", String(newId), "--status", "failed", "--note", "session failed to start"])
            hint = "Could not start the receptionist."
            return
        }

        process = task
        callId = newId
        running = true
        wantedOn = true
        callPhase = "waiting"
        status = "Receptionist on"
        hint = path == "whatsapp" ? "Waiting for WhatsApp calls" : "Waiting for calls"
        reloadCalls()
    }

    func stop(reason: String = "stopped") {
        wantedOn = false
        stopAfterCall = false
        process?.terminate()
        if running {
            hint = "Stopping the receptionist."
        } else {
            _ = runBridge(["restore-audio"])
            running = false
            callPhase = "idle"
            status = "Receptionist off"
            hint = "Mac sound is back on your speakers and mic"
        }
        _ = reason
    }

    func openSettings(for task: String) {
        switch task {
        case "mic":
            openPrivacy("Privacy_Microphone")
            AVCaptureDevice.requestAccess(for: .audio) { _ in
                DispatchQueue.main.async { self.readPermissions() }
            }
        case "phone":
            openPrivacy("Privacy_Accessibility")
        case "screen":
            CGRequestScreenCaptureAccess()
            openPrivacy("Privacy_ScreenCapture")
        case "sound":
            refresh()
            hint = setup.blackholeReady ? "BlackHole is ready." : "Install BlackHole 2ch and BlackHole 16ch, then refresh Setup."
        case "iphone":
            iphoneReady = true
            NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:")!)
        case "wa":
            screen = .whatsapp
        case "provider", "key":
            screen = .ai
        default:
            break
        }
        readPermissions()
        refreshHint()
    }

    private func commitChoice() {
        if let payload = runBridge([
            "save-ai",
            "--provider", draftProvider,
            "--model", draftModel,
            "--voice", draftVoice,
            "--language", draftLanguage,
        ]), payload["ok"] as? Bool == true {
            if let ai = payload["ai"] as? [String: Any] { applyAI(ai) }
            aiGood = true
            aiMessage = "Saved."
            refreshHint()
        } else {
            aiGood = false
            aiMessage = "Could not save AI settings."
        }
    }

    private func commitKeyAndChoice() {
        let typed = typedKey.trimmingCharacters(in: .whitespacesAndNewlines)
        if !typed.isEmpty {
            guard let keyURL = writeSecretFile(typed) else {
                aiGood = false
                aiMessage = "Could not save this key."
                return
            }
            guard let payload = runBridge(["save-key", "--provider", draftProvider, "--key-file", keyURL.path, "--status", "ok"]),
                  payload["ok"] as? Bool == true else {
                aiGood = false
                aiMessage = "Could not save this key."
                return
            }
        }
        typedKey = ""
        replacingKey = false
        commitChoice()
    }

    private func writeSecretFile(_ key: String) -> URL? {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("gotchu-key-\(UUID().uuidString)")
        do {
            try key.write(to: url, atomically: true, encoding: .utf8)
            try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: url.path)
            return url
        } catch {
            return nil
        }
    }

    private func applyAI(_ ai: [String: Any]) {
        provider = ai["provider"] as? String ?? provider
        model = ai["model"] as? String ?? model
        voice = ai["voice"] as? String ?? voice
        language = ai["language"] as? String ?? language
        if !aiDraftReady {
            draftProvider = provider
            draftModel = model
            draftVoice = voice
            draftLanguage = language
            aiDraftReady = true
        }
        let gemini = draftProvider != "OpenAI"
        keyPresent = gemini ? (ai["gemini_key_present"] as? Bool ?? false) : (ai["openai_key_present"] as? Bool ?? false)
        keyLast4 = gemini ? (ai["gemini_last4"] as? String ?? "") : (ai["openai_last4"] as? String ?? "")
        keyStatus = gemini ? (ai["gemini_status"] as? String ?? "missing") : (ai["openai_status"] as? String ?? "missing")
        setup.apiKeyPresent = ai["key_present"] as? Bool ?? keyPresent
    }

    private func sessionEnded(code: Int32) {
        outputHandle?.readabilityHandler = nil
        process = nil
        running = false
        callPhase = "idle"
        _ = runBridge(["restore-audio"])
        if let callId {
            let note = code == 0 ? "session ended" : "session stopped with code \(code)"
            _ = runBridge(["finish-call", "--id", String(callId), "--status", code == 0 ? "ended" : "failed", "--note", note])
        }
        callId = nil
        reloadCalls()
        let stayOn = wantedOn && !stopAfterCall && code == 0
        stopAfterCall = false
        if stayOn {
            hint = "Waiting for calls"
            let sessionPath = path == .whatsapp ? "whatsapp" : "phone"
            start(path: sessionPath)
            return
        }
        wantedOn = false
        status = "Receptionist off"
        hint = "Mac sound is back on your speakers and mic"
        refresh()
    }

    private func noteSessionText(_ text: String) {
        let lowered = text.lowercased()
        if lowered.contains("whatsapp call connected") || lowered.contains("playing cached greeting") || lowered.contains("call already active") {
            callPhase = "live"
            hint = "AI is talking"
        } else if lowered.contains("whatsapp call is ringing") || lowered.contains("incoming call") {
            callPhase = "ringing"
            hint = path == .whatsapp || path == .both ? "Accept the call in WhatsApp" : "The AI is about to answer"
        } else if lowered.contains("waiting for an incoming") || lowered.contains("waiting for the whatsapp") || lowered.contains("greeting cached") {
            callPhase = "waiting"
            hint = "Waiting for calls"
        } else if lowered.contains("call ended") {
            callPhase = "waiting"
            hint = "Call ended."
        }
    }

    private func refreshHint() {
        guard !running else { return }
        if !turnOnBlocker.isEmpty {
            hint = turnOnBlocker
        } else {
            hint = "Ready. Callers will be told this is an AI test"
        }
        status = "Receptionist off"
    }

    private func reloadCalls() {
        guard let payload = runBridge(["list-calls"]),
              let rows = payload["calls"] as? [[String: Any]] else { return }
        calls = rows.compactMap { row in
            guard let id = row["id"] as? Int else { return nil }
            return CallRow(
                id: id,
                path: row["path"] as? String ?? "",
                status: row["status"] as? String ?? "",
                startedAt: row["started_at"] as? String ?? "",
                endedAt: row["ended_at"] as? String ?? "",
                note: row["note"] as? String ?? ""
            )
        }
    }

    private func runBridge(_ arguments: [String]) -> [String: Any]? {
        Self.runBridge(arguments, python: pythonPath, root: projectRoot)
    }

    nonisolated private static func runBridge(_ arguments: [String], python: String, root: URL) -> [String: Any]? {
        let task = Process()
        task.executableURL = URL(fileURLWithPath: python)
        task.arguments = ["desktop_bridge.py"] + arguments
        task.currentDirectoryURL = root
        var environment = ProcessInfo.processInfo.environment
        environment["GOTCHU_DATA_DIR"] = environment["GOTCHU_DATA_DIR"] ?? ""
        if environment["GOTCHU_DATA_DIR"] == "" {
            environment.removeValue(forKey: "GOTCHU_DATA_DIR")
        }
        task.environment = environment
        let pipe = Pipe()
        task.standardOutput = pipe
        task.standardError = pipe
        do {
            try task.run()
            task.waitUntilExit()
        } catch {
            return nil
        }
        let data = pipe.fileHandleForReading.readDataToEndOfFile()
        guard let payload = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            return nil
        }
        return payload
    }

    private func requestMic() {
        AVCaptureDevice.requestAccess(for: .audio) { _ in
            DispatchQueue.main.async { self.readPermissions() }
        }
    }

    private func readPermissions() {
        micAllowed = AVCaptureDevice.authorizationStatus(for: .audio) == .authorized
        phoneAllowed = AXIsProcessTrusted()
        screenAllowed = CGPreflightScreenCaptureAccess()
    }

    private func openPrivacy(_ pane: String) {
        if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?\(pane)") {
            NSWorkspace.shared.open(url)
        }
    }
}

struct ContentView: View {
    @StateObject private var session = SessionController.shared

    var body: some View {
        VStack(spacing: 0) {
            header
            ZStack {
                screenBody
                    .opacity(session.screen == .whatsapp ? 0 : 1)
                    .allowsHitTesting(session.screen != .whatsapp)
                WhatsAppScreen(session: session)
                    .opacity(session.screen == .whatsapp ? 1 : 0)
                    .allowsHitTesting(session.screen == .whatsapp)
            }
            nav
        }
        .background(GotchuTheme.bg)
        .foregroundStyle(GotchuTheme.ink)
        .font(.custom("Barlow", size: 16))
        .onAppear { session.refresh() }
    }

    private var header: some View {
        HStack(spacing: 10) {
            GotchuFace(phase: session.running ? session.callPhase : "off", size: 24)
            Text("Gotchu")
                .font(.custom("Barlow-Bold", size: 18))
            Spacer()
            Text(session.businessName.isEmpty ? "Business" : session.businessName)
                .foregroundStyle(GotchuTheme.muted)
            if session.screen != .home {
                Capsule()
                    .fill(lampColor)
                    .frame(width: 22, height: 8)
                Text(session.headline)
                    .font(.custom("Barlow-SemiBold", size: 15))
            }
        }
        .padding(.horizontal, 20)
        .padding(.vertical, 14)
        .overlay(alignment: .bottom) { Rectangle().fill(GotchuTheme.line).frame(height: 1) }
    }

    private var lampColor: Color {
        if session.callPhase == "ringing" { return GotchuTheme.ring }
        if session.running { return GotchuTheme.on }
        return Color(red: 0.56, green: 0.60, blue: 0.58)
    }

    @ViewBuilder
    private var screenBody: some View {
        switch session.screen {
        case .home: HomeScreen(session: session)
        case .setup: SetupScreen(session: session)
        case .business: BusinessScreen(session: session)
        case .ai: AIScreen(session: session)
        case .calls: CallsScreen(session: session)
        case .whatsapp: Color.clear
        }
    }

    private var nav: some View {
        HStack(spacing: 0) {
            ForEach(Screen.allCases, id: \.self) { item in
                Button {
                    session.screen = item
                } label: {
                    HStack(spacing: 8) {
                        Image(systemName: item.symbol)
                            .font(.system(size: 16, weight: .semibold))
                        Text(item.rawValue)
                            .font(.custom("Barlow-SemiBold", size: 16))
                    }
                    .frame(maxWidth: .infinity, minHeight: 52)
                    .contentShape(Rectangle())
                    .background(session.screen == item ? Color(red: 0.784, green: 0.812, blue: 0.796) : Color.clear)
                }
                .buttonStyle(.plain)
                .frame(maxWidth: .infinity, minHeight: 52)
                .contentShape(Rectangle())
                .overlay(alignment: .leading) {
                    if item != .home { Rectangle().fill(GotchuTheme.line).frame(width: 1).allowsHitTesting(false) }
                }
            }
        }
        .overlay(alignment: .top) { Rectangle().fill(GotchuTheme.line).frame(height: 1) }
    }
}

struct HomeScreen: View {
    @ObservedObject var session: SessionController

    var body: some View {
        HStack(alignment: .center, spacing: 40) {
            RockerSwitch(session: session)
            VStack(alignment: .leading, spacing: 16) {
                VStack(alignment: .leading, spacing: 6) {
                    Text(session.headline)
                        .font(.custom("Barlow-SemiBold", size: 46))
                    Text(session.hint)
                        .font(.custom("Barlow", size: 19))
                        .foregroundStyle(session.running || session.canTurnOn ? GotchuTheme.muted : GotchuTheme.warn)
                }
                if !session.running && session.setupStepsLeft > 0 {
                    Button("Open Setup") { session.screen = .setup }
                        .buttonStyle(GotchuButton(kind: .warn))
                }
                if session.running {
                    liveBar
                }
                statusRows
                if !session.running {
                    HStack(spacing: 8) {
                        ForEach(CallPath.allCases, id: \.self) { item in
                            Button(item.rawValue) { session.path = item }
                                .buttonStyle(GotchuButton(kind: session.path == item ? .ink : .light))
                        }
                    }
                }
                recent
                Spacer(minLength: 0)
            }
        }
        .padding(.horizontal, 36)
        .padding(.vertical, 22)
    }

    private var liveBar: some View {
        HStack {
            VStack(alignment: .leading) {
                Text(session.path == .whatsapp ? "WhatsApp call" : "Phone call")
                Text(session.callPhase == "ringing" ? "Ringing" : "On")
                    .font(.custom("Barlow-SemiBold", size: 28))
            }
            Spacer()
            if session.callPhase == "ringing" && session.path != .phone {
                Button("Open WhatsApp") { session.screen = .whatsapp }
                    .buttonStyle(GotchuButton(kind: .mint))
            }
            Button("Turn off after this call") { session.stopAfterCall.toggle() }
                .buttonStyle(GotchuButton(kind: session.stopAfterCall ? .mint : .ghostLight))
            Button("Stop receptionist") { session.stop() }
                .buttonStyle(GotchuButton(kind: .light))
        }
        .padding(16)
        .background(GotchuTheme.ink)
        .foregroundStyle(Color(red: 0.945, green: 0.957, blue: 0.949))
        .clipShape(RoundedRectangle(cornerRadius: 14))
    }

    private var statusRows: some View {
        VStack(spacing: 0) {
            statusRow("Phone", phoneText)
            HStack {
                Text("WhatsApp").font(.custom("Barlow-SemiBold", size: 16)).frame(width: 120, alignment: .leading)
                if session.whatsappLoggedIn {
                    Text("Logged in")
                } else {
                    Button("Scan QR to log in") { session.screen = .whatsapp }
                        .buttonStyle(.plain)
                        .foregroundStyle(GotchuTheme.warn)
                        .underline()
                }
                Spacer()
            }
            .frame(minHeight: 40)
            .overlay(alignment: .bottom) { Rectangle().fill(GotchuTheme.line).frame(height: 1) }
            HStack {
                Text("AI").font(.custom("Barlow-SemiBold", size: 16)).frame(width: 120, alignment: .leading)
                if session.keyPresent && session.keyStatus != "bad" {
                    Text("\(session.provider) · \(session.model) · Key saved")
                } else {
                    Button(session.keyPresent ? "Fix AI key" : "Add AI key") { session.screen = .ai }
                        .buttonStyle(.plain)
                        .foregroundStyle(GotchuTheme.warn)
                        .underline()
                }
                Spacer()
            }
            .frame(minHeight: 40)
            .overlay(alignment: .bottom) { Rectangle().fill(GotchuTheme.line).frame(height: 1) }
        }
    }

    private var phoneText: String {
        if !session.running { return session.setupStepsLeft == 0 ? "Ready" : "Not ready" }
        if session.path == .whatsapp { return "Not in use" }
        return session.callPhase == "live" ? "Live" : "Watching"
    }

    private func statusRow(_ label: String, _ value: String) -> some View {
        HStack {
            Text(label).font(.custom("Barlow-SemiBold", size: 16)).frame(width: 120, alignment: .leading)
            Text(value)
            Spacer()
        }
        .frame(minHeight: 40)
        .overlay(alignment: .bottom) { Rectangle().fill(GotchuTheme.line).frame(height: 1) }
    }

    private var recent: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text("Recent calls").font(.custom("Barlow-SemiBold", size: 17))
            if session.calls.isEmpty {
                Text("Calls will show here after the first one ends.")
                    .foregroundStyle(GotchuTheme.muted)
                    .padding(.top, 8)
                    .overlay(alignment: .top) { Rectangle().fill(GotchuTheme.line).frame(height: 1) }
            } else {
                ForEach(session.calls.prefix(5)) { call in
                    HStack {
                        Text(shortTime(call.startedAt)).frame(width: 70, alignment: .leading)
                        Text(call.path.capitalized).frame(width: 90, alignment: .leading)
                        Text(call.status.capitalized).frame(width: 80, alignment: .leading)
                        Text(call.note).foregroundStyle(GotchuTheme.muted)
                        Spacer()
                    }
                    .padding(.vertical, 5)
                    .overlay(alignment: .top) { Rectangle().fill(GotchuTheme.line).frame(height: 1) }
                }
            }
        }
    }
}

struct RockerSwitch: View {
    @ObservedObject var session: SessionController

    var body: some View {
        Button {
            if session.running || session.wantedOn {
                session.stop()
            } else {
                session.turnOn()
            }
        } label: {
            VStack(spacing: 0) {
                VStack(spacing: 16) {
                    Capsule()
                        .fill(session.callPhase == "ringing" ? GotchuTheme.ring : (session.running ? GotchuTheme.on : Color(red: 0.56, green: 0.60, blue: 0.58)))
                        .frame(width: 56, height: 10)
                    Text(session.running ? "On" : "Turn on")
                        .font(.custom("Barlow-SemiBold", size: 26))
                        .foregroundStyle(GotchuTheme.ink)
                }
                .frame(width: 236, height: 186)
                .background(session.running ? GotchuTheme.well : GotchuTheme.card)
                .clipShape(UnevenRoundedRectangle(topLeadingRadius: 28, bottomLeadingRadius: 6, bottomTrailingRadius: 6, topTrailingRadius: 28))
                VStack {
                    Text(session.running ? "Turn off" : "Off")
                        .font(.custom("Barlow-SemiBold", size: 26))
                        .foregroundStyle(session.running ? GotchuTheme.ink : GotchuTheme.muted)
                }
                .frame(width: 236, height: 186)
                .background(session.running ? GotchuTheme.card : GotchuTheme.well)
                .clipShape(UnevenRoundedRectangle(topLeadingRadius: 6, bottomLeadingRadius: 28, bottomTrailingRadius: 28, topTrailingRadius: 6))
            }
            .padding(14)
            .frame(width: 264, height: 400)
            .background(Color(red: 0.725, green: 0.753, blue: 0.737))
            .clipShape(RoundedRectangle(cornerRadius: 40))
        }
        .buttonStyle(.plain)
        .accessibilityLabel(session.running ? "Turn off" : "Turn on")
    }
}

struct SetupScreen: View {
    @ObservedObject var session: SessionController

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                VStack(alignment: .leading, spacing: 4) {
                    Text("Setup").font(.custom("Barlow-SemiBold", size: 34))
                    Text(session.setupStepsLeft == 0
                         ? (session.whatsappLoggedIn ? "Everything is ready" : "Phone is ready. Log in to WhatsApp to use it too")
                         : "\(session.setupStepsLeft) steps left before you can turn the receptionist on")
                        .foregroundStyle(GotchuTheme.muted)
                        .font(.custom("Barlow", size: 18))
                }
                Spacer()
                if session.setupStepsLeft == 0 {
                    Button("Go to Home") { session.screen = .home }
                        .buttonStyle(GotchuButton(kind: .ink))
                }
                Button("Refresh") { session.refresh() }
                    .buttonStyle(GotchuButton(kind: .light))
            }
            ScrollView {
                VStack(spacing: 0) {
                    ForEach(session.setupTasks) { task in
                        HStack(spacing: 16) {
                            Capsule()
                                .fill(task.done ? GotchuTheme.on : Color(red: 0.851, green: 0.392, blue: 0.059))
                                .frame(width: 34, height: 8)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(task.label).font(.custom("Barlow-SemiBold", size: 17))
                                if !task.done {
                                    Text(task.why).foregroundStyle(GotchuTheme.muted).font(.custom("Barlow", size: 15))
                                }
                            }
                            Spacer()
                            if task.tick {
                                Toggle("I agree", isOn: $session.informed)
                                    .toggleStyle(.checkbox)
                                    .font(.custom("Barlow-SemiBold", size: 16))
                            } else if task.done {
                                Text("Done").foregroundStyle(Color(red: 0.05, green: 0.42, blue: 0.21)).font(.custom("Barlow-SemiBold", size: 16))
                            } else {
                                Button(task.button) { session.openSettings(for: task.id) }
                                    .buttonStyle(GotchuButton(kind: .light))
                            }
                        }
                        .frame(minHeight: 52)
                        .overlay(alignment: .top) { Rectangle().fill(GotchuTheme.line).frame(height: 1) }
                    }
                }
            }
        }
        .padding(.horizontal, 36)
        .padding(.vertical, 22)
    }
}

struct BusinessScreen: View {
    @ObservedObject var session: SessionController

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack {
                VStack(alignment: .leading, spacing: 4) {
                    Text("Business").font(.custom("Barlow-SemiBold", size: 34))
                    Text("The AI answers only from what you write here")
                        .foregroundStyle(GotchuTheme.muted)
                        .font(.custom("Barlow", size: 18))
                }
                Spacer()
                Button(session.advanced ? "Simple fields" : "Advanced") {
                    session.advanced.toggle()
                    session.businessSaved = false
                }
                .buttonStyle(GotchuButton(kind: .light))
                Button(session.businessSaved ? "Saved" : "Save") { session.saveProfile() }
                    .buttonStyle(GotchuButton(kind: session.businessSaved ? .good : .ink))
            }
            if session.advanced {
                Text("Full knowledge text").font(.custom("Barlow-SemiBold", size: 16))
                TextEditor(text: $session.knowledge)
                    .font(.custom("Barlow", size: 16))
                    .scrollContentBackground(.hidden)
                    .padding(10)
                    .background(GotchuTheme.field)
                    .overlay(RoundedRectangle(cornerRadius: 10).stroke(Color(red: 0.514, green: 0.565, blue: 0.545)))
                    .clipShape(RoundedRectangle(cornerRadius: 10))
                    .onChange(of: session.knowledge) { _, _ in session.businessSaved = false }
            } else {
                ScrollView {
                    HStack(alignment: .top, spacing: 28) {
                        VStack(alignment: .leading, spacing: 12) {
                            field("Business name", text: $session.businessName)
                            area("Greeting", text: $session.greeting)
                            field("Hours", text: $session.hours)
                            area("Services and classes", text: $session.services)
                        }
                        VStack(alignment: .leading, spacing: 10) {
                            Text("Plans and prices").font(.custom("Barlow-SemiBold", size: 16))
                            ForEach($session.plans) { $plan in
                                HStack {
                                    TextField("Plan", text: $plan.name)
                                        .textFieldStyle(.plain)
                                        .padding(.horizontal, 12)
                                        .frame(minHeight: 44)
                                        .background(GotchuTheme.field)
                                        .clipShape(RoundedRectangle(cornerRadius: 10))
                                    TextField("Price", text: $plan.price)
                                        .textFieldStyle(.plain)
                                        .padding(.horizontal, 12)
                                        .frame(width: 136, height: 44)
                                        .background(GotchuTheme.field)
                                        .clipShape(RoundedRectangle(cornerRadius: 10))
                                }
                            }
                            Button("Add a plan") {
                                session.plans.append(PlanRow(name: "", price: ""))
                                session.businessSaved = false
                            }
                            .buttonStyle(.plain)
                            .underline()
                            area("Things the AI must not guess", text: $session.neverGuess)
                            Text("If a caller asks, the AI offers a callback instead.")
                                .foregroundStyle(GotchuTheme.muted)
                                .font(.custom("Barlow", size: 15))
                        }
                    }
                }
            }
        }
        .padding(.horizontal, 36)
        .padding(.vertical, 22)
        .onChange(of: session.businessName) { _, _ in session.businessSaved = false }
    }

    private func field(_ title: String, text: Binding<String>) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title).font(.custom("Barlow-SemiBold", size: 16))
            TextField(title, text: text)
                .textFieldStyle(.plain)
                .padding(.horizontal, 12)
                .frame(minHeight: 44)
                .background(GotchuTheme.field)
                .overlay(RoundedRectangle(cornerRadius: 10).stroke(Color(red: 0.514, green: 0.565, blue: 0.545)))
                .clipShape(RoundedRectangle(cornerRadius: 10))
        }
    }

    private func area(_ title: String, text: Binding<String>) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title).font(.custom("Barlow-SemiBold", size: 16))
            TextEditor(text: text)
                .font(.custom("Barlow", size: 16))
                .scrollContentBackground(.hidden)
                .frame(minHeight: 78)
                .padding(8)
                .background(GotchuTheme.field)
                .overlay(RoundedRectangle(cornerRadius: 10).stroke(Color(red: 0.514, green: 0.565, blue: 0.545)))
                .clipShape(RoundedRectangle(cornerRadius: 10))
        }
    }
}

struct AIScreen: View {
    @ObservedObject var session: SessionController

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            VStack(alignment: .leading, spacing: 4) {
                Text("AI").font(.custom("Barlow-SemiBold", size: 34))
                Text("Choose how the receptionist talks")
                    .foregroundStyle(GotchuTheme.muted)
                    .font(.custom("Barlow", size: 18))
            }
            HStack(alignment: .top, spacing: 32) {
                VStack(alignment: .leading, spacing: 14) {
                    picker("Provider", selection: $session.draftProvider, options: ["Gemini", "OpenAI"])
                        .onChange(of: session.draftProvider) { _, value in
                            if value == "OpenAI" {
                                session.draftModel = "gpt-realtime-2.1"
                                session.draftVoice = "marin"
                            } else {
                                session.draftModel = "gemini-live-1"
                                session.draftVoice = "Kore"
                            }
                            session.typedKey = ""
                            session.replacingKey = false
                            session.aiMessage = ""
                            session.refresh()
                        }
                    if session.draftProvider == "OpenAI" {
                        Text("You can save OpenAI now. Calls with it come in the next version.")
                            .foregroundStyle(GotchuTheme.muted)
                            .font(.custom("Barlow", size: 15))
                        picker("Model", selection: $session.draftModel, options: ["gpt-realtime-2.1", "gpt-realtime-2.1-mini"])
                        picker("Voice", selection: $session.draftVoice, options: ["marin", "cedar", "alloy", "ash", "coral", "sage"])
                    } else {
                        picker("Model", selection: $session.draftModel, options: ["gemini-live-1", "gemini-3.8-live", "gemini-3.8-live-extended-thinking"])
                        picker("Voice", selection: $session.draftVoice, options: ["Kore", "Puck", "Zephyr", "Charon", "Aoede", "Leda"])
                    }
                    picker("Language", selection: $session.draftLanguage, options: ["Auto", "English", "Hindi", "Hinglish", "Marathi"])
                }
                .frame(minWidth: 320, maxWidth: 420)
                keyCard
            }
            HStack {
                Text(session.running ? "This call keeps the current model. Changes start with the next call." : "")
                    .foregroundStyle(GotchuTheme.muted)
                Spacer()
                Button(session.testingKey ? "Testing" : "Test key") { session.testKey() }
                    .buttonStyle(GotchuButton(kind: .light))
                    .disabled(session.testingKey)
                Button("Save") { session.saveAI() }
                    .buttonStyle(GotchuButton(kind: .ink))
            }
            .padding(.top, 8)
            .overlay(alignment: .top) { Rectangle().fill(GotchuTheme.line).frame(height: 1) }
            Spacer()
        }
        .padding(.horizontal, 36)
        .padding(.vertical, 22)
    }

    private var keyCard: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack(spacing: 12) {
                Capsule().fill(keyLamp).frame(width: 44, height: 10)
                Text(keyTitle).font(.custom("Barlow-SemiBold", size: 26))
            }
            if showInput {
                Text("\(session.draftProvider) API key").font(.custom("Barlow-SemiBold", size: 16))
                SecureField("Paste key here", text: $session.typedKey)
                    .textFieldStyle(.plain)
                    .padding(.horizontal, 12)
                    .frame(minHeight: 46)
                    .background(GotchuTheme.field)
                    .clipShape(RoundedRectangle(cornerRadius: 10))
            } else {
                Text("\(session.draftProvider) API key").font(.custom("Barlow-SemiBold", size: 16))
                HStack {
                    Text(session.keyLast4.isEmpty ? "Key saved" : "•••••••••• \(session.keyLast4)")
                        .padding(.horizontal, 12)
                        .frame(maxWidth: .infinity, minHeight: 46, alignment: .leading)
                        .background(GotchuTheme.bg)
                        .clipShape(RoundedRectangle(cornerRadius: 10))
                    Button("Replace key") {
                        session.replacingKey = true
                        session.typedKey = ""
                        session.aiMessage = ""
                    }
                    .buttonStyle(GotchuButton(kind: .light))
                }
            }
            if !session.aiMessage.isEmpty {
                Text(session.aiMessage)
                    .foregroundStyle(session.aiGood ? Color(red: 0.04, green: 0.35, blue: 0.18) : Color(red: 0.56, green: 0.20, blue: 0.04))
            }
            if session.replacingKey && session.keyPresent {
                Button("Keep the old key") {
                    session.replacingKey = false
                    session.typedKey = ""
                }
                .buttonStyle(.plain)
                .underline()
            }
            if !showInput && !session.removingKey && !session.running {
                Button("Remove key") { session.removingKey = true }
                    .buttonStyle(.plain)
                    .foregroundStyle(Color(red: 0.56, green: 0.20, blue: 0.04))
                    .underline()
            }
            if session.removingKey {
                Text("Remove this key? The receptionist cannot turn on without one.")
                HStack {
                    Button("Remove key") { session.removeKey() }
                        .buttonStyle(GotchuButton(kind: .warn))
                    Button("Keep it") { session.removingKey = false }
                        .buttonStyle(GotchuButton(kind: .light))
                }
            }
            Text("Your key stays on this Mac. It never appears in calls or logs.")
                .font(.custom("Barlow", size: 15))
                .foregroundStyle(GotchuTheme.muted)
                .padding(.top, 8)
        }
        .padding(22)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(GotchuTheme.well)
        .clipShape(RoundedRectangle(cornerRadius: 26))
    }

    private var showInput: Bool {
        !session.keyPresent || session.replacingKey
    }

    private var keyTitle: String {
        if session.testingKey { return "Testing key" }
        if !session.typedKey.isEmpty { return "Key not tested" }
        if !session.keyPresent { return "Key missing" }
        if session.keyStatus == "bad" { return "Key not working" }
        return "Key saved"
    }

    private var keyLamp: Color {
        if session.testingKey { return GotchuTheme.ring }
        if !session.keyPresent || session.keyStatus == "bad" { return Color(red: 0.851, green: 0.392, blue: 0.059) }
        return GotchuTheme.on
    }

    private func picker(_ title: String, selection: Binding<String>, options: [String]) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title).font(.custom("Barlow-SemiBold", size: 16))
            Picker(title, selection: selection) {
                ForEach(options, id: \.self) { Text($0).tag($0) }
            }
            .labelsHidden()
            .pickerStyle(.menu)
            .frame(maxWidth: .infinity, minHeight: 46, alignment: .leading)
            .padding(.horizontal, 8)
            .background(GotchuTheme.field)
            .overlay(RoundedRectangle(cornerRadius: 10).stroke(Color(red: 0.514, green: 0.565, blue: 0.545)))
            .clipShape(RoundedRectangle(cornerRadius: 10))
        }
    }
}

struct CallsScreen: View {
    @ObservedObject var session: SessionController

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack {
                Text("Calls").font(.custom("Barlow-SemiBold", size: 34))
                Spacer()
                ForEach(["All", "Phone", "WhatsApp"], id: \.self) { item in
                    Button(item) { session.callFilter = item }
                        .buttonStyle(GotchuButton(kind: session.callFilter == item ? .ink : .light))
                }
            }
            if filtered.isEmpty {
                Spacer()
                VStack(spacing: 12) {
                    Text("No calls yet").font(.custom("Barlow-SemiBold", size: 28))
                    Text("Turn the receptionist on, then call your business number from another phone.")
                        .foregroundStyle(GotchuTheme.muted)
                        .multilineTextAlignment(.center)
                    Button("Go to Home") { session.screen = .home }
                        .buttonStyle(GotchuButton(kind: .ink))
                }
                .frame(maxWidth: .infinity)
                Spacer()
            } else {
                ScrollView {
                    VStack(alignment: .leading, spacing: 6) {
                        HStack {
                            Text("Time").frame(width: 90, alignment: .leading)
                            Text("Called on").frame(width: 120, alignment: .leading)
                            Text("Status").frame(width: 110, alignment: .leading)
                            Text("Outcome")
                            Spacer()
                            Text("Length")
                        }
                        .font(.custom("Barlow-Medium", size: 15))
                        .foregroundStyle(GotchuTheme.muted)
                        ForEach(filtered) { call in
                            HStack {
                                Text(shortTime(call.startedAt)).frame(width: 90, alignment: .leading)
                                Text(call.path.capitalized).frame(width: 120, alignment: .leading)
                                Text(call.status.capitalized)
                                    .font(.custom("Barlow-SemiBold", size: 16))
                                    .frame(width: 110, alignment: .leading)
                                Text(call.note)
                                Spacer()
                                Text(length(call))
                            }
                            .padding(.vertical, 7)
                            .overlay(alignment: .top) { Rectangle().fill(GotchuTheme.line).frame(height: 1) }
                        }
                    }
                }
            }
        }
        .padding(.horizontal, 36)
        .padding(.vertical, 22)
    }

    private var filtered: [CallRow] {
        session.calls.filter { call in
            session.callFilter == "All" || call.path.capitalized == session.callFilter
        }
    }

    private func length(_ call: CallRow) -> String {
        guard let start = ISO8601DateFormatter().date(from: call.startedAt),
              let end = ISO8601DateFormatter().date(from: call.endedAt) else { return "" }
        let seconds = max(0, Int(end.timeIntervalSince(start)))
        return "\(seconds / 60):" + String(format: "%02d", seconds % 60)
    }
}

struct WhatsAppScreen: View {
    @ObservedObject var session: SessionController

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("WhatsApp").font(.custom("Barlow-SemiBold", size: 34))
                Capsule()
                    .fill(session.whatsappLoggedIn ? GotchuTheme.on : Color(red: 0.851, green: 0.392, blue: 0.059))
                    .frame(width: 34, height: 8)
                Text(session.whatsappLoggedIn ? "Logged in" : "Scan QR to log in")
                    .font(.custom("Barlow-SemiBold", size: 18))
                    .foregroundStyle(session.whatsappLoggedIn ? Color(red: 0.05, green: 0.42, blue: 0.21) : GotchuTheme.warn)
                Spacer()
                if session.whatsappLoggedIn {
                    Button("Log out") { session.logoutWhatsApp() }
                        .buttonStyle(.plain)
                        .underline()
                }
            }
            if session.running {
                HStack {
                    Text(session.callPhase == "live" ? "Live" : session.headline)
                        .font(.custom("Barlow-SemiBold", size: 28))
                    Text(session.hint)
                    Spacer()
                    Button("Stop receptionist") { session.stop() }
                        .buttonStyle(GotchuButton(kind: .light))
                }
                .padding(14)
                .background(GotchuTheme.ink)
                .foregroundStyle(Color.white)
                .clipShape(RoundedRectangle(cornerRadius: 14))
            }
            if !session.whatsappLoggedIn {
                Text("Open WhatsApp on your phone, open Linked devices, tap Link a device, then point your phone at the code.")
                    .foregroundStyle(GotchuTheme.muted)
            }
            WhatsAppBrowser(session: session)
                .clipShape(RoundedRectangle(cornerRadius: 16))
                .overlay(RoundedRectangle(cornerRadius: 16).stroke(Color(red: 0.725, green: 0.753, blue: 0.737), lineWidth: 10))
                .onAppear { session.checkWhatsAppLogin() }
        }
        .padding(.horizontal, 28)
        .padding(.vertical, 18)
    }
}

struct GotchuFace: View {
    let phase: String
    let size: CGFloat

    var body: some View {
        ZStack {
            RoundedRectangle(cornerRadius: size * 0.28)
                .fill(GotchuTheme.ink)
            HStack(spacing: size * 0.16) {
                eye(left: true)
                eye(left: false)
            }
        }
        .frame(width: size, height: size)
    }

    @ViewBuilder
    private func eye(left: Bool) -> some View {
        if phase == "off" {
            Capsule().fill(Color(red: 0.66, green: 0.71, blue: 0.69)).frame(width: size * 0.24, height: size * 0.08)
        } else if phase == "ringing" {
            Circle().fill(GotchuTheme.ring).frame(width: size * 0.22, height: size * 0.22)
        } else if phase == "live" {
            Circle().fill(GotchuTheme.live).frame(width: size * 0.2, height: size * 0.2)
        } else if left {
            Circle().fill(GotchuTheme.live).frame(width: size * 0.2, height: size * 0.2)
        } else {
            Capsule().fill(GotchuTheme.live).frame(width: size * 0.26, height: size * 0.09)
        }
    }
}

struct GotchuButton: ButtonStyle {
    enum Kind { case ink, light, warn, mint, good, ghostLight }
    var kind: Kind

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.custom("Barlow-SemiBold", size: 16))
            .padding(.horizontal, 16)
            .frame(minHeight: 44)
            .background(background)
            .foregroundStyle(foreground)
            .clipShape(RoundedRectangle(cornerRadius: 10))
            .opacity(configuration.isPressed ? 0.85 : 1)
    }

    private var background: Color {
        switch kind {
        case .ink: return GotchuTheme.ink
        case .light: return GotchuTheme.card
        case .warn: return GotchuTheme.warn
        case .mint: return Color(red: 0.498, green: 0.878, blue: 0.651)
        case .good: return Color(red: 0.05, green: 0.42, blue: 0.21)
        case .ghostLight: return Color.clear
        }
    }

    private var foreground: Color {
        switch kind {
        case .ink, .warn, .good: return .white
        case .mint: return Color(red: 0.06, green: 0.15, blue: 0.10)
        case .light: return GotchuTheme.ink
        case .ghostLight: return Color.white
        }
    }
}

struct WhatsAppBrowser: NSViewRepresentable {
    @ObservedObject var session: SessionController

    func makeCoordinator() -> Coordinator {
        Coordinator(session: session)
    }

    func makeNSView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.mediaTypesRequiringUserActionForPlayback = []
        let view = WKWebView(frame: .zero, configuration: config)
        view.navigationDelegate = context.coordinator
        view.uiDelegate = context.coordinator
        view.customUserAgent = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        session.attachWhatsApp(view)
        if let url = URL(string: "https://web.whatsapp.com") {
            view.load(URLRequest(url: url))
        }
        return view
    }

    func updateNSView(_ nsView: WKWebView, context: Context) {
        session.attachWhatsApp(nsView)
    }

    final class Coordinator: NSObject, WKNavigationDelegate, WKUIDelegate {
        let session: SessionController

        init(session: SessionController) {
            self.session = session
        }

        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
            Task { @MainActor in
                session.attachWhatsApp(webView)
            }
        }

        func webView(
            _ webView: WKWebView,
            requestMediaCapturePermissionFor origin: WKSecurityOrigin,
            initiatedByFrame frame: WKFrameInfo,
            type: WKMediaCaptureType,
            decisionHandler: @escaping (WKPermissionDecision) -> Void
        ) {
            decisionHandler(.grant)
        }
    }
}

func shortTime(_ iso: String) -> String {
    let formatter = ISO8601DateFormatter()
    guard let date = formatter.date(from: iso) else { return iso }
    let out = DateFormatter()
    out.dateFormat = "H:mm"
    return out.string(from: date)
}
