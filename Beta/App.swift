import SwiftUI
import AppKit
import AVFoundation
import UniformTypeIdentifiers

struct Method: Identifiable, Decodable {
    let id: String
    let name: String
    let detail: String
    let engine: String
    var available: Bool {
        if #available(macOS 26, *) { return true }
        return engine != "apple"
    }
}

struct TestKit {
    let interviews: URL
    let key: String

    static func find(beside app: URL) -> TestKit? {
        let directory = app.deletingLastPathComponent().appendingPathComponent("Test Files")
        let settings = directory.appendingPathComponent("Sunno Test.json")
        let interviews = directory.appendingPathComponent("Sunno Interviews.zip")
        let files = FileManager.default
        guard files.isReadableFile(atPath: interviews.path),
              let info = try? settings.resourceValues(forKeys: [.fileSizeKey, .isRegularFileKey]),
              info.isRegularFile == true, (info.fileSize ?? .max) <= 8192,
              let data = try? Data(contentsOf: settings),
              let config = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              config["format"] as? Int == 1, let digest = config["interviews_sha256"] as? String,
              digest.count == 64, digest.allSatisfy({ $0.isHexDigit }) else { return nil }
        let build = Bundle.main.object(forInfoDictionaryKey: "SunnoReleaseVersion") as? String ?? ""
        return TestKit(interviews: interviews, key: "completed.\(build).\(digest)")
    }
}

struct Caption: Equatable {
    let id: Int
    var text: String
    var draft: Bool
}

@MainActor final class Session: ObservableObject {
    @Published var captions: [Caption] = []
    @Published var status = "Ready"
    @Published var issue = ""
    @Published var active = false
    @Published var listening = false
    @Published var paused = false
    @Published var stopping = false
    @Published var report: URL?
    @Published var checking = false
    let methods: [Method]
    let kit = TestKit.find(beside: Bundle.main.bundleURL)
    var didCheckKit = false
    private var automaticKey: String?
    private var process: Process?
    private var input: FileHandle?
    private var offset = 0
    private var activity: NSObjectProtocol?

    static var engine: URL {
        #if BETA_RENDER
        URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
        #else
        Bundle.main.bundleURL.appendingPathComponent("Contents/Resources/engine")
        #endif
    }

    init() {
        do {
            let data = try Data(contentsOf: Self.engine.appendingPathComponent("Beta/methods.json"))
            methods = try JSONDecoder().decode([Method].self, from: data)
        } catch {
            methods = []
            issue = "The speech methods could not be read. Reinstall Sunno Beta."
        }
        if let path = UserDefaults.standard.string(forKey: "lastReport"),
           FileManager.default.fileExists(atPath: path) {
            report = URL(fileURLWithPath: path)
        }
    }

    func listen(_ method: String, _ source: String) async {
        guard !active, !checking else { return }
        checking = true
        defer { checking = false }
        if source != "microphone", !CGPreflightScreenCaptureAccess(), !CGRequestScreenCaptureAccess() {
            issue = "Allow Sunno Beta in Privacy & Security > Screen & System Audio Recording, then reopen the app."
            return
        }
        if source != "loopback" {
            let granted = await AVCaptureDevice.requestAccess(for: .audio)
            if !granted {
                issue = "Allow Sunno Beta in Privacy & Security > Microphone, then try again."
                return
            }
        }
        offset = captions.last?.id ?? 0
        start(["--live", source, "--methods", method], live: true)
    }

    func start(_ args: [String], live: Bool, automatic: String? = nil) {
        guard !active else { return }
        let task = Process(), pipe = Pipe(), control = Pipe()
        task.executableURL = Self.engine.appendingPathComponent("python/bin/python3")
        task.currentDirectoryURL = Self.engine
        task.arguments = ["-B", "-u", "-m", "Beta.run", "--gui"] + args
        var env = ProcessInfo.processInfo.environment
        for name in ["PYTHONPATH", "PYTHONHOME", "PYTHONUSERBASE"] { env.removeValue(forKey: name) }
        env["PYTHONNOUSERSITE"] = "1"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONUTF8"] = "1"
        task.environment = env
        task.standardInput = control
        task.standardOutput = pipe
        task.standardError = FileHandle.nullDevice
        do {
            try task.run()
        } catch {
            issue = "The speech engine could not start. \(error.localizedDescription)"
            return
        }
        automaticKey = automatic
        self.process = task
        input = control.fileHandleForWriting
        listening = live
        active = true
        issue = ""
        status = "Preparing"
        activity = ProcessInfo.processInfo.beginActivity(
            options: [.userInitiated, .idleSystemSleepDisabled], reason: "Sunno Beta transcription")
        DispatchQueue.global(qos: .userInitiated).async {
            var buffer = Data()
            while true {
                let data = pipe.fileHandleForReading.availableData
                guard !data.isEmpty else { break }
                buffer.append(data)
                while let newline = buffer.firstIndex(of: 10) {
                    let payload = Data(buffer[..<newline])
                    buffer.removeSubrange(...newline)
                    DispatchQueue.main.async { [weak self] in self?.receive(payload) }
                }
            }
            task.waitUntilExit()
            DispatchQueue.main.async { [weak self] in
                guard let self else { return }
                if let activity = self.activity { ProcessInfo.processInfo.endActivity(activity) }
                self.activity = nil
                if task.terminationStatus != 0 && self.issue.isEmpty && !self.stopping && self.status != "Comparison finished" {
                    self.issue = "The worker stopped. Check the report or retry with another method."
                }
                if self.listening || self.status == "Stopping" { self.status = "Ready" }
                self.automaticKey = nil
                self.process = nil
                self.input = nil
                self.paused = false
                self.stopping = false
                self.listening = false
                self.active = false
                self.captions.removeAll(where: { $0.draft })
            }
        }
    }

    func command(_ text: String) {
        try? input?.write(contentsOf: Data((text + "\n").utf8))
    }

    func stop() {
        stopping = true
        status = "Stopping"
        command("stop")
        try? input?.close()
    }

    func togglePause() {
        paused.toggle()
        command(paused ? "pause" : "resume")
        status = paused ? "Paused" : "Connecting"
        if paused { captions.removeAll(where: { $0.draft }) }
    }

    private func receive(_ data: Data) {
        guard let event = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let type = event["type"] as? String, !stopping || type == "report" else { return }
        let message = event["message"] as? String ?? ""
        switch type {
        case "progress": status = message
        case "status":
            if paused { return }
            if event["running"] as? Bool == true { status = "Listening"; issue = "" }
            else { status = (event["state"] as? String)?.capitalized ?? "Connecting" }
        case "input":
            if !message.isEmpty && !paused { issue = message }
        case "failure", "error": issue = message
        case "report":
            if let path = event["path"] as? String {
                report = URL(fileURLWithPath: path)
                UserDefaults.standard.set(path, forKey: "lastReport")
                status = message
                if let key = automaticKey, !stopping, let report {
                    if event["complete"] as? Bool == true {
                        UserDefaults.standard.set(path, forKey: key)
                    }
                    NSWorkspace.shared.open(report)
                }
            }
        case "partial", "final", "correction", "discard":
            guard let uid = event["id"] as? Int, !paused else { return }
            let id = offset + uid
            let text = event["text"] as? String ?? ""
            if type == "discard" || text.isEmpty {
                captions.removeAll(where: { $0.id == id && $0.draft })
                return
            }
            let line = Caption(id: id, text: text, draft: type == "partial")
            if captions.last == line { return }
            if let i = captions.lastIndex(where: { $0.id == id }) {
                captions[i] = line
            } else if let i = captions.firstIndex(where: { $0.id > id }) {
                captions.insert(line, at: i)
            } else { captions.append(line) }
        default: break
        }
    }
}

// Keep the native selection, scroll position and history when only a draft or a review changes.
struct Transcript: NSViewRepresentable {
    let lines: [Caption]

    final class Coordinator {
        var previous: [Caption] = []
        var ranges: [NSRange] = []
    }

    func makeCoordinator() -> Coordinator { Coordinator() }
    func makeNSView(context: Context) -> NSScrollView {
        let scroll = NSTextView.scrollableTextView()
        let text = scroll.documentView as! NSTextView
        text.isEditable = false
        text.drawsBackground = false
        text.textContainerInset = NSSize(width: 23, height: 20)
        scroll.drawsBackground = false
        scroll.autohidesScrollers = true
        scroll.hasVerticalScroller = true
        return scroll
    }

    func updateNSView(_ scroll: NSScrollView, context: Context) {
        guard let text = scroll.documentView as? NSTextView, let store = text.textStorage else { return }
        let cache = context.coordinator
        let nearEnd = text.bounds.height - scroll.contentView.bounds.maxY < 54
        let oldOrigin = scroll.contentView.bounds.origin
        var index = min(cache.previous.count, lines.count)
        if index > 0 && cache.previous[index-1] != lines[index-1] { index -= 1 }
        // Earlier phrases can change after a live final, including insertions.
        if let diff = zip(cache.previous.prefix(index), lines.prefix(index)).firstIndexOfChange {
            index = diff
        }
        guard index < lines.count || index < cache.previous.count else { return }
        store.beginEditing()
        if index < cache.ranges.count {
            let start = cache.ranges[index].location
            store.deleteCharacters(in: NSRange(location: start, length: store.length-start))
            cache.ranges.removeSubrange(index...)
        }
        let para = NSMutableParagraphStyle()
        para.paragraphSpacing = 13
        para.lineSpacing = 3
        for line in lines.dropFirst(index) {
            let chunk = NSAttributedString(string: line.text + "\n", attributes: [
                .font: NSFont.systemFont(ofSize: 24), .paragraphStyle: para,
                .foregroundColor: line.draft ? NSColor.secondaryLabelColor : NSColor.labelColor])
            cache.ranges.append(NSRange(location: store.length, length: chunk.length))
            store.append(chunk)
        }
        store.endEditing()
        cache.previous = lines
        if let container = text.textContainer { text.layoutManager?.ensureLayout(for: container) }
        if nearEnd {
            text.scrollRangeToVisible(NSRange(location: store.length, length: 0))
        } else {
            scroll.contentView.scroll(to: oldOrigin)
        }
    }
}

private extension Sequence where Element == (Caption, Caption) {
    var firstIndexOfChange: Int? { enumerated().first { $0.element.0 != $0.element.1 }?.offset }
}

private struct StartStyle: ButtonStyle {
    @Environment(\.accessibilityReduceMotion) var reduceMotion
    @Environment(\.isEnabled) var enabled
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(.body.weight(.medium)).foregroundStyle(.white)
            .padding(.horizontal, 17).frame(minHeight: 32)
            .background(RoundedRectangle(cornerRadius: 8, style: .continuous)
                .fill(Color.accentColor).brightness(configuration.isPressed ? -0.21 : -0.13))
            .opacity(enabled ? 1 : 0.6)
            .scaleEffect(configuration.isPressed && !reduceMotion ? 0.97 : 1)
            .animation(reduceMotion ? nil : .spring(response: 0.22, dampingFraction: 0.85),
                       value: configuration.isPressed)
    }
}

struct BetaView: View {
    @ObservedObject var session: Session
    @AppStorage("method") var method = "eou-whisper"
    @AppStorage("source") var source = "loopback"
    @AppStorage("suite") var suite = "quick"
    @AppStorage("scope") var scope = "all"
    @AppStorage("twice") var twice = false
    @AppStorage("interviews") var interviewPath = ""
    var interviews: Bool { !interviewPath.isEmpty }
    @SwiftUI.State var bench = false
    @Environment(\.accessibilityReduceMotion) var reduceMotion
    var selected: Method? { session.methods.first { $0.id == method } }
    var locked: Bool { session.active || session.checking }
    var allMethods: Bool { bench && scope == "all" }
    var count: Int { session.methods.filter { $0.available }.count }

    var body: some View {
        HStack(spacing: 0) {
            VStack(alignment: .leading, spacing: 15) {
                Text(allMethods ? "Included methods (\(count))" : "Method").font(.headline).padding(.horizontal, 15)
                ScrollView {
                    VStack(spacing: 3) {
                        ForEach(session.methods) { item in
                            if allMethods {
                                HStack(spacing: 9) {
                                    Image(systemName: item.available ? "checkmark" : "minus")
                                        .foregroundStyle(item.available ? Color.accentColor : Color.secondary)
                                        .frame(width: 14)
                                    Text(item.name).lineLimit(1).minimumScaleFactor(0.92)
                                    Spacer(minLength: 1)
                                }
                                .foregroundStyle(item.available ? Color.primary : Color.secondary)
                                .padding(.horizontal, 9).frame(height: 32).help(item.detail)
                            } else {
                                Button {
                                    method = item.id
                                } label: {
                                    HStack(spacing: 9) {
                                        Image(systemName: method == item.id ? "checkmark.circle.fill" : "circle")
                                            .foregroundStyle(method == item.id ? Color.accentColor : .secondary)
                                        Text(item.name).lineLimit(1).minimumScaleFactor(0.92)
                                        Spacer(minLength: 1)
                                    }
                                    .padding(.horizontal, 9).frame(height: 32)
                                    .background(RoundedRectangle(cornerRadius: 7).fill(
                                        method == item.id ? Color.accentColor.opacity(0.14) : .clear))
                                    .contentShape(Rectangle())
                                }
                                .disabled(locked || !item.available)
                                .accessibilityAddTraits(method == item.id ? .isSelected : [])
                                .buttonStyle(.plain)
                                .help(item.detail)
                            }
                        }
                    }.padding(.horizontal, 7)
                }
                Divider()
                Text(allMethods ? (count < session.methods.count ?
                        "Apple Speech methods require macOS 26 or later." :
                        "Each method runs separately on the same speech clips.") :
                        (selected?.detail ?? "")).font(.callout).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true).padding(.horizontal, 16).frame(minHeight: 65, alignment: .top)
            }
            .frame(width: 237).padding(.vertical, 16).background(.regularMaterial)
            Divider()
            VStack(spacing: 0) {
                HStack {
                    Picker("Mode", selection: $bench) {
                        Text("Live captions").tag(false)
                        Text("Compare").tag(true)
                    }.labelsHidden().pickerStyle(.segmented).fixedSize().disabled(locked)
                    Spacer()
                    if !bench {
                        Button("Clear") { session.captions.removeAll() }
                            .disabled(session.captions.isEmpty || locked)
                    }
                }.padding(18)
                Divider()
                if bench { comparison }
                else if session.captions.isEmpty {
                    VStack(spacing: 13) {
                        Image(systemName: "waveform").font(.system(size: 35, weight: .medium)).foregroundStyle(.tint)
                        Text(session.listening ? session.status : "Live English captions").font(.title2.weight(.semibold))
                        Text(session.listening ? selected?.name ?? "" : "Choose your audio source and press Start.")
                            .foregroundStyle(.secondary)
                    }.frame(maxWidth: .infinity, maxHeight: .infinity)
                } else { Transcript(lines: session.captions) }
                Divider()
                VStack(alignment: .leading, spacing: 10) {
                    if !session.issue.isEmpty {
                        Text(session.issue).foregroundStyle(.primary).textSelection(.enabled).lineLimit(5)
                    }
                    HStack {
                        if session.active && (!session.listening || session.status != "Listening") && !session.paused {
                            ProgressView().controlSize(.small)
                        }
                        Text(session.status).foregroundStyle(.secondary).monospacedDigit().lineLimit(2)
                        Spacer()
                    }
                    HStack {
                        if !bench {
                            Picker("Audio source", selection: $source) {
                                Text("System audio").tag("loopback")
                                Text("Microphone").tag("microphone")
                                Text("Microphone + system audio").tag("combined")
                            }.labelsHidden().frame(maxWidth: 218).disabled(locked)
                        } else if let report = session.report {
                            Button("Open report") { NSWorkspace.shared.open(report) }
                            Button("Show in Finder") { NSWorkspace.shared.activateFileViewerSelecting([report]) }
                        }
                        Spacer()
                        if session.active {
                            if session.listening {
                                Button(session.paused ? "Resume" : "Pause") { session.togglePause() }
                                    .disabled(session.stopping || !(session.paused || session.status == "Listening"))
                            }
                            Button(bench ? "Cancel" : "Stop") { session.stop() }.disabled(session.stopping)
                        } else {
                            Button(bench ? "Run comparison" : "Start") {
                                if bench {
                                    var args = ["--suite", suite, "--repeat", twice ? "2" : "1"]
                                    if interviews { args += ["--interviews", interviewPath] }
                                    if scope == "pair" { args += ["--methods", "control", method] }
                                    session.start(args, live: false)
                                } else {
                                    Task { await session.listen(method, source) }
                                }
                            }
                            .buttonStyle(StartStyle()).keyboardShortcut(.defaultAction)
                            .disabled(locked || count == 0 || (!allMethods && selected?.available != true))
                        }
                    }.controlSize(.large)
                }.padding(18)
            }.frame(minWidth: 500)
        }
        .frame(minWidth: 760, idealWidth: 940, minHeight: 555, idealHeight: 730)
        .animation(reduceMotion ? nil : .easeOut(duration: 0.18), value: bench)
        .onChange(of: bench) { _, _ in
            if !locked {
                session.issue = ""
                session.status = "Ready"
            }
        }
        .onAppear { startTestKit() }
        .onDisappear { if session.active { session.stop() } }
    }

    private func startTestKit() {
        guard !session.didCheckKit, let kit = session.kit, !locked, count > 0 else { return }
        session.didCheckKit = true
        bench = true
        scope = "all"
        suite = "full"
        twice = false
        interviewPath = kit.interviews.path
        if let path = UserDefaults.standard.string(forKey: kit.key),
           FileManager.default.fileExists(atPath: path) {
            session.report = URL(fileURLWithPath: path)
            return
        }
        session.start(["--suite", "full", "--interviews", kit.interviews.path],
                      live: false, automatic: kit.key)
    }

    private func chooseInterviews() {
        let picker = NSOpenPanel()
        picker.title = "Choose interview samples"
        picker.message = "Select a Sunno interview ZIP or its unzipped folder. The audio and results stay on this Mac."
        picker.allowedContentTypes = [.zip, .folder]
        picker.canChooseDirectories = true
        picker.canChooseFiles = true
        picker.allowsMultipleSelection = false
        picker.prompt = "Use interviews"
        guard picker.runModal() == .OK, let url = picker.url else { return }
        interviewPath = url.path
        session.issue = ""
        session.status = "Ready"
    }

    private var comparison: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                Text("Compare methods").font(.title.weight(.semibold))
                Text(interviews ?
                     "Compare both sides of your calls. Draft transcripts show where methods disagree. Your audio stays on this Mac." :
                     "Test live speech at real speed. Choose your interview ZIP to use your own conversations.")
                    .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                Grid(alignment: .leading, horizontalSpacing: 15, verticalSpacing: 14) {
                    GridRow {
                        Text("Audio")
                        HStack {
                            Text(interviews ? "My interviews" : "Built-in clips")
                            Spacer()
                            Button(interviews ? "Change…" : "Use interviews…") { chooseInterviews() }
                            if interviews {
                                Button("Use built-in") {
                                    interviewPath = ""
                                    session.issue = ""
                                    session.status = "Ready"
                                }
                            }
                        }
                    }
                    GridRow {
                        Text("Methods")
                        Picker("Methods", selection: $scope) {
                            Text("All available methods").tag("all")
                            Text("Selected + Whisper large-v3").tag("pair")
                        }.labelsHidden()
                    }
                    GridRow {
                        Text("Test")
                        Picker("Test", selection: $suite) {
                            Text(interviews ? "Quick · 6 excerpts" : "Quick · 8 clips").tag("quick")
                            Text(interviews ? "Full · 18 excerpts" : "Full · 29 clips").tag("full")
                            Text(interviews ? "Endurance · Includes continuous speech" : "Endurance · 121 clips").tag("endurance")
                        }.labelsHidden()
                    }
                }
                Toggle("Repeat in reverse order", isOn: $twice)
                Divider()
                Text("About \(minutes) min of audio").font(.headline)
                Text(session.kit != nil && interviewPath == session.kit?.interviews.path ?
                     "Speech models are included. macOS may download Apple Speech. Your report opens when the automatic test finishes." :
                     "Allow extra time for setup and final captions. First use downloads models to this Mac. Keep 12 GB free for the full selection.")
                    .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }.disabled(locked).padding(30).frame(maxWidth: 620, alignment: .leading)
        }.frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    private var minutes: Int {
        let count = scope == "all" ? session.methods.filter(\.available).count : (method == "control" ? 1 : 2)
        let seconds = interviews ? (suite == "quick" ? 54.3 : suite == "full" ? 206.6 : 390.8)
                                 : (suite == "quick" ? 44.4 : suite == "full" ? 224.4 : 843)
        return max(1, Int((Double(count * (twice ? 2 : 1)) * seconds / 60).rounded()))
    }
}

final class Delegate: NSObject, NSApplicationDelegate {
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}

#if !BETA_RENDER
@main struct SunnoBeta: App {
    @NSApplicationDelegateAdaptor(Delegate.self) var delegate
    @StateObject private var session = Session()
    var body: some Scene {
        Window("Sunno Beta", id: "beta") {
            BetaView(session: session)
        }.defaultSize(width: 940, height: 730)
    }
}

#endif
