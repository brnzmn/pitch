import AppKit
import Foundation
import SwiftUI

struct Recording: Decodable, Identifiable {
    let id: String
    let title: String
    let date: String

    static let sourceDate: DateFormatter = {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.dateFormat = "yyyy-MM-dd HH:mm:ss.SSS XXXXX"
        return formatter
    }()

    var menuTitle: String {
        let summary = title.trimmingCharacters(in: .whitespacesAndNewlines).components(separatedBy: .newlines).first ?? ""
        let shortened = summary.count > 58 ? String(summary.prefix(57)) + "…" : summary
        let local = Self.sourceDate.date(from: date)?.formatted(date: .abbreviated, time: .shortened) ?? date
        return shortened.isEmpty ? local : local + "  ·  " + shortened
    }
}

struct Detail: Decodable {
    let id: String
    let text: String
    let context: String
    let cues: [Cue]
    let receipt: String?

    var receiptDescription: String? {
        switch receipt {
        case "with_notes": return "Pitch matched this dictation on Send. The submission included voice notes."
        case "without_notes": return "Pitch matched this dictation on Send and found no cues to attach."
        case "unmatched": return "No automatic Codex match recorded for this dictation."
        default: return nil
        }
    }
    struct Cue: Decodable {
        let kind: String
        let start: Double
        let end: Double
        let words: [Int]?
        let betweenWords: [Int]?
        let take: Int?
        let takes: Int?
        let textTakes: Int?
        let semitones: Double?
        let levelDb: Double?
        let rangeSemitones: Double?
        let moveSemitones: Double?
        let durationS: Double?
        let durationRatio: Double?
        let deliveryTone: String?
        let phraseEnding: String?
        let syllablesPerSecond: Double?
        let ironyScore: Double?
        let windowLaughter: Double?

        func label(tokens: [String]) -> String {
            var anchor = ""
            if let betweenWords, betweenWords.count == 2, betweenWords[0] >= 1,
               betweenWords[0] < betweenWords[1], betweenWords[1] <= tokens.count {
                anchor = "between words \(betweenWords[0]) and \(betweenWords[1])"
            } else if let words, words.count == 2, words[0] >= 1, words[1] >= words[0], words[1] <= tokens.count {
                anchor = "“" + tokens[(words[0] - 1)..<words[1]].joined(separator: " ") + "”"
            }
            if kind == "measured_delivery", let take, let takes {
                return (anchor.isEmpty ? "Repeated word" : anchor) + " · take \(take) of \(takes)"
            }
            let name = ["shout": "Possible raised voice", "laughter": "Laughter", "rising_pitch": "Rising pitch",
                        "isolated_word": "Drawn-out sound", "emphasis": "Emphasis", "pause": "Pause", "voice_reading": "Phrase delivery estimate"][kind] ?? kind.replacingOccurrences(of: "_", with: " ")
            return name + (anchor.isEmpty ? "" : " · " + anchor)
        }

        var measurement: String? {
            if kind == "voice_reading" {
                let tone = deliveryTone ?? "uncertain"
                var phrases = [["positive", "neutral", "frustrated", "sad"].contains(tone) ?
                    "The model estimates a \(tone) tone in this phrase." :
                    "The model is unsure of the tone of this phrase."]
                let endings = ["rise": "Pitch rises at the end.", "fall": "Pitch falls at the end.",
                               "level": "Pitch stays level at the end."]
                if let phraseEnding, let description = endings[phraseEnding] { phrases.append(description) }
                if windowLaughter != nil { phrases.append("Possible laughter somewhere in this interval.") }
                if let syllablesPerSecond {
                    phrases.append(String(format: "Pace is about %.1f syllables per second.", syllablesPerSecond))
                }
                if let ironyScore {
                    phrases.append(String(format: "Possible irony, model score %.2f.", ironyScore))
                }
                return phrases.joined(separator: " ")
            }
            guard kind == "measured_delivery", let semitones, let levelDb, let rangeSemitones,
                  let moveSemitones, let durationS, let durationRatio else { return nil }
            let comparison = String(format: "Compared with other takes, pitch is %+.1f semitones, level %+.1f dB, duration %.2f×.", semitones, levelDb, durationRatio)
            let movement = String(format: "This take lasts %.2f s. Pitch change is %+.1f semitones from early to late, range %.1f semitones.", durationS, moveSemitones, rangeSemitones)
            let difference: String
            if let takes, let textTakes, takes != textTakes {
                difference = " \(takes) takes measured, \(textTakes) occurrences in the transcript."
            } else {
                difference = ""
            }
            return comparison + "\n" + movement + difference
        }
        var timeRange: String { String(format: "%.2f–%.2f s", start, end) }
    }
    var tokens: [String] {
        let pattern = #"[\p{L}\p{N}]+(?:['’][\p{L}\p{N}]+)*"#
        guard let regex = try? NSRegularExpression(pattern: pattern) else { return [] }
        let source = text as NSString
        return regex.matches(in: text, range: NSRange(location: 0, length: source.length)).map {
            source.substring(with: $0.range)
        }
    }

    var prompt: String {
        context.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? text : text + "\n\n" + context
    }
}

struct Feedback: Decodable {
    let labels: [Label]
    struct Label: Decodable {
        let scope: String
        let intent: String
        let kind: String?
        let start: Double?
        let end: Double?
    }

    // Fixed vocabulary shared with feedback/tool.py. No free text is ever stored.
    static let intents: [(key: String, title: String)] = [
        ("playful", "Playful or teasing"), ("appreciation", "Sincere appreciation"),
        ("correction", "Correcting something"), ("question", "Asking a question"),
        ("instruction", "Emphatic instruction"), ("unsure", "Not sure"),
    ]
    static func title(_ key: String) -> String { intents.first { $0.key == key }?.title ?? key }

    var recording: String? { labels.first { $0.scope == "recording" }?.intent }

    func intent(for cue: Detail.Cue) -> String? {
        let rounded = { (value: Double) in (value * 100).rounded() / 100 }
        return labels.first {
            $0.scope == "event" && $0.kind == cue.kind && $0.start.map { abs($0 - rounded(cue.start)) < 0.006 } == true
                && $0.end.map { abs($0 - rounded(cue.end)) < 0.006 } == true
        }?.intent
    }
}

struct HelperFailure: LocalizedError {
    let message: String
    var errorDescription: String? { message }
}

// Each request owns one child. UI selection changes cancel the previous child.
final class ChildProcess: @unchecked Sendable {
    let process = Process()
    private let lock = NSLock()
    private var cancelled = false

    func start() throws {
        lock.lock()
        defer { lock.unlock() }
        if cancelled { throw CancellationError() }
        try process.run()
    }

    func cancel() {
        lock.lock()
        defer { lock.unlock() }
        cancelled = true
        if process.isRunning { process.terminate() }
    }
}

struct Library {
    let helper: URL
    let python: URL

    init(variable: String = "PITCH_LIBRARY_HELPER", installed: String = "scripts/library.py") {
        let env = ProcessInfo.processInfo.environment
        let support = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/Pitch/runtime/" + installed)
        let bundled = Bundle.main.resourceURL?.appendingPathComponent("runtime/" + installed)
        helper = env[variable].map { URL(fileURLWithPath: $0) }
            ?? (PitchApp.isPreview ? bundled : nil) ?? support
        python = URL(fileURLWithPath: env["PITCH_PYTHON"] ?? "/usr/bin/python3")
    }

    func run(_ arguments: [String]) async throws -> Data {
        guard FileManager.default.isReadableFile(atPath: helper.path) else {
            throw HelperFailure(message: "The Pitch library helper is missing. Install the local runtime and choose Refresh.")
        }
        let child = ChildProcess()
        return try await withTaskCancellationHandler {
            try await Task.detached {
                let pipe = Pipe()
                let log = FileManager.default.temporaryDirectory.appendingPathComponent("pitch-helper-" + UUID().uuidString)
                guard FileManager.default.createFile(atPath: log.path, contents: Data(), attributes: [.posixPermissions: 0o600]) else {
                    throw HelperFailure(message: "Pitch could not prepare its temporary workspace. Try again.")
                }
                defer { try? FileManager.default.removeItem(at: log) }
                let err = try FileHandle(forWritingTo: log)
                defer { try? err.close() }
                child.process.executableURL = python
                child.process.arguments = [helper.path] + arguments
                child.process.standardOutput = pipe
                child.process.standardError = err
                child.process.standardInput = FileHandle.nullDevice
                var environment = ProcessInfo.processInfo.environment
                let search = ["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin"]
                environment["PATH"] = ([environment["PATH"] ?? ""] + search).joined(separator: ":")
                if PitchApp.isPreview {
                    let state = FileManager.default.homeDirectoryForCurrentUser
                        .appendingPathComponent("Library/Application Support/Pitch/v2-preview")
                    environment["PITCH_STATE_DIR"] = environment["PITCH_STATE_DIR"] ?? state.path
                    environment["PITCH_FEEDBACK_DB"] = environment["PITCH_FEEDBACK_DB"]
                        ?? state.appendingPathComponent("feedback.sqlite").path
                }
                environment["PYTHONDONTWRITEBYTECODE"] = "1"
                child.process.environment = environment
                try child.start()
                let output = pipe.fileHandleForReading.readDataToEndOfFile()
                child.process.waitUntilExit()
                guard child.process.terminationStatus == 0 else {
                    throw HelperFailure(message: "Pitch could not finish this request. Refresh the list and try again.")
                }
                return output
            }.value
        } onCancel: {
            child.cancel()
        }
    }
}

@MainActor final class PitchModel: ObservableObject {
    @Published var recordings: [Recording] = []
    @Published var selectedID = ""
    @Published var detail: Detail?
    @Published var status = ""
    @Published var listing = false
    @Published var analyzing = false
    @Published var reviewing = false
    @Published var feedback: Feedback?
    @Published var saving = false

    private let library = Library()
    private let feedbackTool = Library(variable: "PITCH_FEEDBACK_HELPER", installed: "feedback/tool.py")
    private var feedbackRequest: Task<Void, Never>?
    private var listRequest: Task<Void, Never>?
    private var detailRequest: Task<Void, Never>?
    private var reviewRequest: Task<Void, Never>?
    private var selectionVersion = 0
    private var copyShortcut: Any?
    private var pendingCopy: (version: Int, clipboardCount: Int, window: NSWindow)?

    func refresh(onActivation: Bool = false) {
        if onActivation && (listing || saving || reviewing) { return }
        listRequest?.cancel()
        listing = true
        if !onActivation { status = "Reading recent Wispr Flow dictations…" }
        listRequest = Task {
            do {
                let data = try await library.run(["list"])
                let values = try JSONDecoder().decode([Recording].self, from: data)
                guard !Task.isCancelled else { return }
                // Follow incoming dictations while viewing the latest one. Keep an older take selected for review.
                let keepSelection = selectedID != recordings.first?.id && values.contains { $0.id == selectedID }
                let next = keepSelection ? selectedID : values.first?.id ?? ""
                recordings = values
                listing = false
                if !onActivation || next != selectedID || (detail == nil && !analyzing) {
                    select(next)
                } else {
                    completePendingCopy()
                }
            } catch {
                guard !Task.isCancelled else { return }
                listing = false
                select("")
                recordings = []
                status = problem(error, fallback: "The recent recording list could not be read. Choose Refresh to retry.")
            }
        }
    }

    func select(_ id: String) {
        selectionVersion += 1
        if id == selectedID {
            pendingCopy?.version = selectionVersion
        } else {
            pendingCopy = nil
        }
        let version = selectionVersion
        detailRequest?.cancel()
        reviewRequest?.cancel()
        reviewing = false
        feedbackRequest?.cancel()
        saving = false
        selectedID = id
        detail = nil
        feedback = nil
        if id.isEmpty {
            analyzing = false
            status = "No recent Codex dictations with audio. Dictate with Wispr Flow in Codex, then choose Refresh."
            return
        }
        status = "Reading delivery from the selected recording…"
        analyzing = true
        detailRequest = Task {
            do {
                let value = try await readDetail(id)
                guard !Task.isCancelled, version == selectionVersion else { return }
                detail = value
                analyzing = false
                status = ""
                completePendingCopy()
                loadFeedback(id, version: version)
            } catch {
                guard !Task.isCancelled, version == selectionVersion else { return }
                pendingCopy = nil
                analyzing = false
                status = problem(error, fallback: "This recording could not be analyzed. Choose Refresh to retry.")
            }
        }
    }

    private func readDetail(_ id: String) async throws -> Detail {
        let data = try await library.run(["detail", id])
        let value = try JSONDecoder().decode(Detail.self, from: data)
        guard value.id == id else {
            throw HelperFailure(message: "The recording changed while loading. Choose Refresh to reload it.")
        }
        return value
    }

    var feedbackAvailable: Bool { FileManager.default.isReadableFile(atPath: feedbackTool.helper.path) }

    private func loadFeedback(_ id: String, version: Int) {
        guard feedbackAvailable else { return }
        feedbackRequest = Task {
            guard let data = try? await feedbackTool.run(["get", id]),
                  let value = try? JSONDecoder().decode(Feedback.self, from: data),
                  !Task.isCancelled, version == selectionVersion else { return }
            feedback = value
        }
    }

    /// Saves or clears (intent nil) what the speaker meant, for the whole recording (cue nil) or one cue span.
    func setMeaning(_ intent: String?, cue: Detail.Cue? = nil) {
        guard !selectedID.isEmpty, !listing, !saving, feedbackAvailable else { return }
        let id = selectedID
        let version = selectionVersion
        var arguments = intent.map { ["set", id, $0] } ?? ["clear", id]
        if let cue {
            arguments += ["--kind", cue.kind, "--start", String(format: "%.2f", cue.start), "--end", String(format: "%.2f", cue.end)]
        }
        saving = true
        status = "Updating the prompt with your label change…"
        feedbackRequest?.cancel()
        feedbackRequest = Task {
            do {
                let data = try await feedbackTool.run(arguments)
                let value = try JSONDecoder().decode(Feedback.self, from: data)
                guard !Task.isCancelled, version == selectionVersion else { return }
                feedback = value
                do {
                    let updated = try await readDetail(id)
                    guard !Task.isCancelled, version == selectionVersion else { return }
                    detail = updated
                } catch {
                    guard !Task.isCancelled, version == selectionVersion else { return }
                    detail = nil
                    saving = false
                    status = "Your label change was saved. Choose Refresh to reload the updated prompt."
                    return
                }
                saving = false
                status = intent.map { "Saved on this recording only: " + Feedback.title($0) + "." } ?? "Label removed."
            } catch {
                guard !Task.isCancelled, version == selectionVersion else { return }
                saving = false
                detail = nil
                status = "Pitch could not verify your label change. Choose Refresh before copying."
            }
        }
    }

    var copyableDetail: Detail? {
        guard !analyzing, !saving, let detail, detail.id == selectedID, !detail.text.isEmpty else { return nil }
        return detail
    }

    var canRequestCopy: Bool {
        copyableDetail != nil || ((analyzing || listing) && !saving && !selectedID.isEmpty)
    }

    func enableCopyShortcut() {
        guard copyShortcut == nil else { return }
        copyShortcut = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { [weak self] event in
            let modifiers = event.modifierFlags.intersection([.command, .control, .option, .shift])
            guard modifiers == .command, event.charactersIgnoringModifiers?.lowercased() == "c",
                  let window = NSApp.keyWindow, window == NSApp.mainWindow, window.attachedSheet == nil,
                  event.window == nil || event.window == window
            else { return event }
            guard let self, self.canRequestCopy else { return event }
            // Let AppKit route the original shortcut, including SwiftUI's selected-text command.
            let version = self.selectionVersion
            let before = NSPasteboard.general.changeCount
            DispatchQueue.main.async { [weak self, weak window] in
                guard let self, let window, NSApp.isActive, NSApp.keyWindow == window,
                      version == self.selectionVersion, NSPasteboard.general.changeCount == before else { return }
                self.copyPrompt()
            }
            return event
        }
    }

    func disableCopyShortcut() {
        if let copyShortcut { NSEvent.removeMonitor(copyShortcut) }
        copyShortcut = nil
        pendingCopy = nil
    }

    func copyPrompt() {
        guard let detail = copyableDetail else {
            if canRequestCopy, let window = NSApp.keyWindow {
                pendingCopy = (selectionVersion, NSPasteboard.general.changeCount, window)
                status = "Will copy this recording when its delivery notes are ready…"
            }
            return
        }
        let clipboard = NSPasteboard.general
        clipboard.clearContents()
        if clipboard.setString(detail.prompt, forType: .string) {
            status = detail.context.isEmpty ? "Transcript copied." : "Transcript and delivery context copied."
        } else {
            status = "The clipboard could not be written. Try Copy again."
        }
    }

    private func completePendingCopy() {
        guard !analyzing, !listing, let request = pendingCopy else { return }
        pendingCopy = nil
        guard request.version == selectionVersion, NSApp.isActive, request.window.isKeyWindow,
              request.clipboardCount == NSPasteboard.general.changeCount else { return }
        copyPrompt()
    }

    func cancelPendingCopy(for window: NSWindow?) {
        guard let request = pendingCopy, request.window == window else { return }
        pendingCopy = nil
        if analyzing { status = "Reading delivery from the selected recording…" }
    }

    func openReview() {
        guard !selectedID.isEmpty, !reviewing else { return }
        let id = selectedID
        let version = selectionVersion
        reviewing = true
        status = "Preparing the playable review…"
        reviewRequest = Task {
            do {
                let data = try await library.run(["review", id])
                guard !Task.isCancelled, version == selectionVersion else { return }
                let path = String(decoding: data, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
                var isDirectory: ObjCBool = false
                guard path.hasPrefix("/"), path.lowercased().hasSuffix(".html"),
                    FileManager.default.fileExists(atPath: path, isDirectory: &isDirectory), !isDirectory.boolValue else {
                    throw HelperFailure(message: "The playable review file could not be found. Try Open waveform again.")
                }
                let opened = NSWorkspace.shared.open(URL(fileURLWithPath: path))
                reviewing = false
                status = opened ? "Waveform review opened in your browser." : "The review could not open. Check your default browser."
            } catch {
                guard !Task.isCancelled, version == selectionVersion else { return }
                reviewing = false
                status = problem(error, fallback: "This waveform review could not be prepared. Choose Refresh to retry.")
            }
        }
    }

    private func problem(_ error: Error, fallback: String) -> String {
        (error as? HelperFailure)?.message ?? fallback
    }
}

/// One optional "What I meant" picker. Shows a speaker-confirmed label or marks the cue as inferred.
struct MeaningMenu: View {
    @ObservedObject var model: PitchModel
    let current: String?
    let cue: Detail.Cue?
    let prompt: String

    var body: some View {
        Menu {
            ForEach(Feedback.intents, id: \.key) { option in
                Button(option.title) { model.setMeaning(option.key, cue: cue) }
            }
            if current != nil {
                Divider()
                Button("Remove my label") { model.setMeaning(nil, cue: cue) }
            }
        } label: {
            if let current {
                Label("You meant: " + Feedback.title(current), systemImage: "person.fill.checkmark")
            } else {
                Text(cue == nil ? prompt : "Inferred · " + prompt)
            }
        }
        .menuStyle(.borderlessButton).fixedSize()
        .foregroundStyle(current == nil ? Color.secondary : Color.teal)
        .disabled(model.listing || model.saving)
        .help(current == nil ? "Detected from audio. Optional: tell Pitch what you meant." : "Confirmed by you for this recording only.")
        .accessibilityLabel(current.map { prompt + ": " + Feedback.title($0) + ", confirmed by you" } ?? prompt + ", not labeled")
    }
}

struct PitchWindow: View {
    @StateObject private var model = PitchModel()
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack(spacing: 10) {
                Image(systemName: "waveform").font(.title).foregroundStyle(.teal).accessibilityHidden(true)
                Text(PitchApp.isPreview ? "Pitch v2 Preview" : "Pitch").font(.largeTitle.bold())
                Spacer()
                Button("Refresh", systemImage: "arrow.clockwise") { model.refresh() }
                    .keyboardShortcut("r", modifiers: .command)
            }
            HStack {
                Text("Recording")
                Picker("Recording", selection: Binding(get: { model.selectedID }, set: {
                    if $0 != model.selectedID { model.select($0) }
                })) {
                    if model.recordings.isEmpty { Text("No recordings").tag("") }
                    ForEach(model.recordings) { Text($0.menuTitle).tag($0.id) }
                }.labelsHidden().disabled(model.recordings.isEmpty)
            }
            Divider()
            if let detail = model.detail {
                ScrollView {
                    VStack(alignment: .leading, spacing: 10) {
                        Text("Transcript").font(.headline)
                        let transcript = detail.text.isEmpty ? "No transcript available." : detail.text
                        Text(transcript)
                            .textSelection(.enabled)
                            .accessibilityElement(children: .ignore)
                            .accessibilityLabel(Text(transcript))
                            .frame(maxWidth: .infinity, alignment: .leading)
                        if let receipt = detail.receiptDescription {
                            Text(receipt).font(.caption).foregroundStyle(.secondary)
                        }
                        Divider().padding(.vertical, 5)
                        if !detail.context.isEmpty {
                            Text(detail.context).textSelection(.enabled)
                        } else {
                            Text("Copy prompt includes the transcript only.").foregroundStyle(.secondary)
                        }
                        HStack {
                            Text("Measurements").font(.headline)
                            Spacer()
                            if model.feedbackAvailable {
                                MeaningMenu(model: model, current: model.feedback?.recording, cue: nil,
                                            prompt: "What I meant overall")
                            }
                        }
                        if !detail.cues.isEmpty {
                            Text("\(detail.cues.count) \(detail.cues.count == 1 ? "detected cue" : "detected cues"). Choose Open waveform to hear the passage.")
                                .font(.caption).foregroundStyle(.secondary)
                            let tokens = detail.tokens
                            ForEach(Array(detail.cues.enumerated()), id: \.offset) { _, cue in
                                HStack {
                                    Text(cue.label(tokens: tokens))
                                    Spacer()
                                    Text(cue.timeRange).monospacedDigit().foregroundStyle(.secondary)
                                    if model.feedbackAvailable {
                                        MeaningMenu(model: model, current: model.feedback?.intent(for: cue), cue: cue,
                                                    prompt: "What I meant")
                                    }
                                }
                                if let measurement = cue.measurement {
                                    Text(measurement).font(.callout).foregroundStyle(.secondary)
                                        .frame(maxWidth: .infinity, alignment: .leading)
                                }
                            }
                        } else {
                            Text("No acoustic measurements for this recording.")
                                .foregroundStyle(.secondary)
                        }
                    }.padding(.trailing, 8)
                }.id(detail.id)
            } else {
                Spacer(minLength: 16)
            }
            Spacer(minLength: 0)
            if model.listing || !model.status.isEmpty {
                HStack(spacing: 8) {
                    if model.listing || model.analyzing || model.reviewing || model.saving {
                        ProgressView().controlSize(.small)
                    }
                    Text(model.listing ? "Reading recent Wispr Flow dictations…" : model.status)
                        .font(.callout).foregroundStyle(.secondary)
                }.frame(maxWidth: .infinity, alignment: .leading)
            }
            Divider()
            HStack {
                Button("Open waveform", systemImage: "waveform", action: model.openReview)
                    .disabled(model.selectedID.isEmpty || model.reviewing || model.analyzing || model.listing)
                Spacer()
                Button("Copy prompt", systemImage: "doc.on.doc", action: model.copyPrompt)
                    .buttonStyle(.borderedProminent)
                    .keyboardShortcut("c", modifiers: [.command, .shift])
                    .disabled(!model.canRequestCopy)
            }
        }
        .padding(24).frame(minWidth: 500, minHeight: 390)
        .onAppear {
            model.enableCopyShortcut()
            model.refresh(onActivation: true)
        }
        .onDisappear { model.disableCopyShortcut() }
        .onReceive(NotificationCenter.default.publisher(for: NSWindow.didResignKeyNotification)) { event in
            model.cancelPendingCopy(for: event.object as? NSWindow)
        }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
            model.refresh(onActivation: true)
        }
        .onOpenURL { url in
            guard url.absoluteString == PitchApp.libraryURL else { return }
            openWindow(id: "library")
            model.refresh(onActivation: true)
            NSApp.activate()
        }
    }
}

@main struct PitchApp: App {
    nonisolated static let isPreview = Bundle.main.bundleIdentifier == "local.baran.pitch.preview"
    static let libraryURL = isPreview ? "pitch-v2-preview://open" : "pitch-dictation://open"

    var body: some Scene {
        Window(Self.isPreview ? "Pitch v2 Preview" : "Pitch", id: "library") { PitchWindow() }
            .defaultSize(width: 680, height: 540)
            .windowResizability(.contentMinSize)
            .handlesExternalEvents(matching: [Self.libraryURL])
    }
}
