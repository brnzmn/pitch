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
    let passages: [Passage]?
    let waveform: Waveform?

    struct Passage: Decodable {
        let quote: String
        let title: String
        let reading: String
        let basis: String
        let style: String
        let start: Double?
        let end: Double?

        var color: Color {
            switch style {
            case "frustration", "anger": return Color(red: 249.0 / 255, green: 155.0 / 255, blue: 131.0 / 255)
            case "sadness", "sad": return Color(red: 156.0 / 255, green: 188.0 / 255, blue: 246.0 / 255)
            case "joy", "happiness", "positive": return Color(red: 181.0 / 255, green: 230.0 / 255, blue: 154.0 / 255)
            case "playful", "amusement", "laughter": return Color(red: 203.0 / 255, green: 176.0 / 255, blue: 237.0 / 255)
            case "uncertainty", "uncertain": return Color(red: 228.0 / 255, green: 203.0 / 255, blue: 135.0 / 255)
            case "fear": return Color(red: 207.0 / 255, green: 173.0 / 255, blue: 245.0 / 255)
            case "disgust": return Color(red: 198.0 / 255, green: 206.0 / 255, blue: 133.0 / 255)
            case "desire": return Color(red: 243.0 / 255, green: 173.0 / 255, blue: 208.0 / 255)
            default: return Color(red: 177.0 / 255, green: 201.0 / 255, blue: 190.0 / 255)
            }
        }

        func range(duration: Double) -> ClosedRange<Double>? {
            guard let start, let end, start.isFinite, end.isFinite,
                  start >= 0, end > start, end <= duration else { return nil }
            return start...end
        }
    }

    struct Waveform: Decodable {
        let duration: Double
        let peaks: [Double]

        var isValid: Bool {
            duration.isFinite && duration > 0 && !peaks.isEmpty &&
                peaks.allSatisfy { $0.isFinite && $0 >= 0 && $0 <= 1 }
        }
    }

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
    @Published var selectedPassage = 0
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
        selectedPassage = 0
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
        let passageNumber: Int?
        if let detail, detail.id == id, let passages = detail.passages,
           passages.indices.contains(selectedPassage) {
            passageNumber = selectedPassage + 1
        } else {
            passageNumber = nil
        }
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
                let reviewURL = URL(fileURLWithPath: path)
                var components = URLComponents(url: reviewURL, resolvingAgainstBaseURL: false)
                if let passageNumber { components?.fragment = "passage=\(passageNumber)" }
                let opened = NSWorkspace.shared.open(components?.url ?? reviewURL)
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

struct PassageView: View {
    let passages: [Detail.Passage]
    let waveform: Detail.Waveform?
    @ObservedObject var model: PitchModel

    private func waveformButton(passage: Detail.Passage, index: Int, width: CGFloat, height: CGFloat) -> some View {
        Button { model.selectedPassage = index } label: {
            VStack(alignment: .leading) {
                if width >= 22 {
                    Text(width >= 140 ? "\(index + 1)  " + passage.title : "\(index + 1)")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(passage.color)
                        .lineLimit(1)
                        .padding(.horizontal, 6).padding(.top, 5)
                }
                Spacer(minLength: 0)
            }
            .frame(width: width, height: height, alignment: .topLeading)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .frame(width: width, height: height)
        .help("Select “" + passage.quote + "”")
        .accessibilityLabel("Waveform passage \(index + 1), " + passage.title + ", “" + passage.quote + "”")
        .accessibilityAddTraits(index == model.selectedPassage ? .isSelected : [])
    }

    private func passageCard(_ passage: Detail.Passage, index: Int) -> some View {
        let title = "\(index + 1)  " + passage.title
        let timed = waveform?.isValid == true && passage.range(duration: waveform?.duration ?? 0) != nil
        return Button { model.selectedPassage = index } label: {
            HStack(alignment: .top, spacing: 12) {
                RoundedRectangle(cornerRadius: 2).fill(passage.color).frame(width: 4)
                VStack(alignment: .leading, spacing: 4) {
                    Text(title).font(.subheadline.bold())
                    Text("“" + passage.quote + "”").font(.callout).foregroundStyle(.secondary)
                    Text(passage.reading).font(.callout)
                    if !timed {
                        Text("Waveform timing unavailable").font(.caption).foregroundStyle(.secondary)
                    }
                }.frame(maxWidth: .infinity, alignment: .leading)
            }
            .padding(10)
            .background(passage.color.opacity(model.selectedPassage == index ? 0.10 : 0.025), in: RoundedRectangle(cornerRadius: 8))
            .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(passage.color.opacity(model.selectedPassage == index ? 0.55 : 0.10)))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel("Passage \(index + 1). " + passage.title + ". “" + passage.quote + "”. " + passage.reading)
        .accessibilityAddTraits(model.selectedPassage == index ? .isSelected : [])
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("What Pitch understood").font(.headline)
            if let waveform, waveform.isValid {
                GeometryReader { geometry in
                    ZStack(alignment: .topLeading) {
                        Canvas { context, size in
                            for (index, passage) in passages.enumerated() {
                                guard let range = passage.range(duration: waveform.duration) else { continue }
                                let rect = CGRect(x: size.width * range.lowerBound / waveform.duration, y: 0,
                                                  width: size.width * (range.upperBound - range.lowerBound) / waveform.duration,
                                                  height: size.height)
                                context.fill(Path(rect), with: .color(passage.color.opacity(index == model.selectedPassage ? 0.18 : 0.05)))
                            }
                            let columns = max(1, min(waveform.peaks.count, Int(size.width / 3)))
                            for column in 0..<columns {
                                let lower = column * waveform.peaks.count / columns
                                let upper = max(lower + 1, (column + 1) * waveform.peaks.count / columns)
                                let peak = waveform.peaks[lower..<upper].max() ?? 0
                                let time = (Double(column) + 0.5) / Double(columns) * waveform.duration
                                let passage = passages.first { $0.range(duration: waveform.duration)?.contains(time) == true }
                                let height = max(2, peak * (size.height - 28) * 0.86)
                                let rect = CGRect(x: Double(column) / Double(columns) * size.width,
                                                  y: 25 + (size.height - 28 - height) / 2,
                                                  width: max(1, size.width / Double(columns) - 1), height: height)
                                context.fill(Path(roundedRect: rect, cornerRadius: 1), with: .color(passage?.color ?? Color.white.opacity(0.35)))
                            }
                        }.accessibilityHidden(true)
                        ForEach(Array(passages.enumerated()), id: \.offset) { index, passage in
                            if let range = passage.range(duration: waveform.duration) {
                                let left = geometry.size.width * CGFloat(range.lowerBound / waveform.duration)
                                let width = geometry.size.width * CGFloat((range.upperBound - range.lowerBound) / waveform.duration)
                                waveformButton(passage: passage, index: index, width: width, height: geometry.size.height)
                                    .offset(x: left)
                            }
                        }
                    }
                }
                .frame(height: 92)
                .background(Color(red: 23.0 / 255, green: 61.0 / 255, blue: 52.0 / 255), in: RoundedRectangle(cornerRadius: 8))
                .clipShape(RoundedRectangle(cornerRadius: 8))
            }
            ForEach(Array(passages.enumerated()), id: \.offset) { index, passage in
                passageCard(passage, index: index)
            }
        }
    }
}

struct PitchWindow: View {
    @StateObject private var model = PitchModel()
    @Environment(\.openWindow) private var openWindow

    private func transcript(_ detail: Detail) -> some View {
        VStack(alignment: .leading, spacing: 7) {
            Text("Transcript").font(.headline)
            let text = detail.text.isEmpty ? "No transcript available." : detail.text
            Text(text)
                .textSelection(.enabled)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(Text(text))
                .frame(maxWidth: .infinity, alignment: .leading)
            if let receipt = detail.receiptDescription {
                Text(receipt).font(.caption).foregroundStyle(.secondary)
            }
        }
    }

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
                    VStack(alignment: .leading, spacing: 14) {
                        if let passages = detail.passages, !passages.isEmpty {
                            PassageView(passages: passages, waveform: detail.waveform, model: model)
                        } else {
                            transcript(detail)
                        }
                        if model.feedbackAvailable {
                            HStack {
                                Spacer()
                                MeaningMenu(model: model, current: model.feedback?.recording, cue: nil,
                                            prompt: "What I meant overall")
                            }
                        }
                        DisclosureGroup("Timing, tone, and evidence") {
                            VStack(alignment: .leading, spacing: 10) {
                                if let passages = detail.passages, !passages.isEmpty {
                                    ForEach(Array(passages.enumerated()), id: \.offset) { _, passage in
                                        VStack(alignment: .leading, spacing: 3) {
                                            HStack {
                                                Text(passage.title).font(.subheadline.bold())
                                                Spacer()
                                                if let start = passage.start, let end = passage.end,
                                                   start.isFinite, end.isFinite, start >= 0, end > start {
                                                    Text(String(format: "%.2f–%.2f s", start, end))
                                                        .monospacedDigit().foregroundStyle(.secondary)
                                                }
                                            }
                                            Text(passage.basis).font(.callout).foregroundStyle(.secondary)
                                        }
                                    }
                                    Divider()
                                    transcript(detail)
                                    Divider()
                                }
                                if !detail.context.isEmpty {
                                    Text(detail.context).textSelection(.enabled)
                                } else {
                                    Text("Copy prompt includes the transcript only.").foregroundStyle(.secondary)
                                }
                                Text("Measurements").font(.headline)
                                if !detail.cues.isEmpty {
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
                            }.padding(.top, 8)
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
            .defaultSize(width: 760, height: 720)
            .windowResizability(.contentMinSize)
            .handlesExternalEvents(matching: [Self.libraryURL])
    }
}
