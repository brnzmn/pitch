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
    let text: String
    let context: String
    let cues: [Cue]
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

        func label(tokens: [String]) -> String {
            var anchor = ""
            if let words, words.count == 2, words[0] >= 1, words[1] >= words[0], words[1] <= tokens.count {
                anchor = "“" + tokens[(words[0] - 1)..<words[1]].joined(separator: " ") + "”"
            } else if let betweenWords, betweenWords.count == 2, betweenWords[0] >= 1,
                      betweenWords[0] <= betweenWords[1], betweenWords[1] <= tokens.count {
                anchor = "between words \(betweenWords[0]) and \(betweenWords[1])"
            }
            if kind == "measured_delivery", let take, let takes {
                return (anchor.isEmpty ? "Repeated word" : anchor) + " · take \(take) of \(takes)"
            }
            let name = ["shout": "Shouted voice", "laughter": "Laughter", "rising_pitch": "Rising pitch",
                        "emphasis": "Emphasis", "pause": "Pause"][kind] ?? kind.replacingOccurrences(of: "_", with: " ")
            return name + (anchor.isEmpty ? "" : " · " + anchor)
        }

        var measurement: String? {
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

    init() {
        let env = ProcessInfo.processInfo.environment
        let support = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/Pitch/runtime/scripts/library.py")
        helper = env["PITCH_LIBRARY_HELPER"].map { URL(fileURLWithPath: $0) } ?? support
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

    private let library = Library()
    private var listRequest: Task<Void, Never>?
    private var detailRequest: Task<Void, Never>?
    private var reviewRequest: Task<Void, Never>?
    private var selectionVersion = 0

    func refresh() {
        listRequest?.cancel()
        listing = true
        status = "Reading recent Wispr Flow dictations…"
        listRequest = Task {
            do {
                let data = try await library.run(["list"])
                let values = try JSONDecoder().decode([Recording].self, from: data)
                guard !Task.isCancelled else { return }
                recordings = values
                let next = values.contains(where: { $0.id == selectedID }) ? selectedID : values.first?.id ?? ""
                listing = false
                select(next)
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
        let version = selectionVersion
        detailRequest?.cancel()
        reviewRequest?.cancel()
        reviewing = false
        selectedID = id
        detail = nil
        if id.isEmpty {
            analyzing = false
            status = "No recent Codex dictations with audio. Dictate with Wispr Flow in Codex, then choose Refresh."
            return
        }
        status = "Reading delivery from the selected recording…"
        analyzing = true
        detailRequest = Task {
            do {
                let data = try await library.run(["detail", id])
                let value = try JSONDecoder().decode(Detail.self, from: data)
                guard !Task.isCancelled, version == selectionVersion else { return }
                detail = value
                analyzing = false
                status = ""
            } catch {
                guard !Task.isCancelled, version == selectionVersion else { return }
                analyzing = false
                status = problem(error, fallback: "This recording could not be analyzed. Choose Refresh to retry.")
            }
        }
    }

    func copyPrompt() {
        guard let detail, !detail.text.isEmpty else { return }
        let clipboard = NSPasteboard.general
        clipboard.clearContents()
        if clipboard.setString(detail.prompt, forType: .string) {
            status = detail.context.isEmpty ? "Transcript copied." : "Transcript and delivery context copied."
        } else {
            status = "The clipboard could not be written. Try Copy again."
        }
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

struct PitchWindow: View {
    @StateObject private var model = PitchModel()

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack(spacing: 10) {
                Image(systemName: "waveform").font(.title).foregroundStyle(.teal).accessibilityHidden(true)
                Text("Pitch").font(.largeTitle.bold())
                Spacer()
                Button("Refresh", systemImage: "arrow.clockwise", action: model.refresh)
                    .keyboardShortcut("r", modifiers: .command)
            }
            HStack {
                Text("Recording")
                Picker("Recording", selection: Binding(get: { model.selectedID }, set: { model.select($0) })) {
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
                        Divider().padding(.vertical, 5)
                        Text("Delivery").font(.headline)
                        if !detail.cues.isEmpty {
                            Text("\(detail.cues.count) \(detail.cues.count == 1 ? "detected cue" : "detected cues"). Choose Open waveform to hear the passage.")
                                .font(.caption).foregroundStyle(.secondary)
                            let tokens = detail.tokens
                            ForEach(Array(detail.cues.enumerated()), id: \.offset) { _, cue in
                                HStack {
                                    Text(cue.label(tokens: tokens))
                                    Spacer()
                                    Text(cue.timeRange).monospacedDigit().foregroundStyle(.secondary)
                                }
                                if let measurement = cue.measurement {
                                    Text(measurement).font(.callout).foregroundStyle(.secondary)
                                        .frame(maxWidth: .infinity, alignment: .leading)
                                }
                            }
                        } else {
                            Text("No delivery context to add. The transcript is available to copy.")
                                .foregroundStyle(.secondary)
                        }
                    }.padding(.trailing, 8)
                }
            } else {
                Spacer(minLength: 16)
            }
            Spacer(minLength: 0)
            if !model.status.isEmpty {
                HStack(spacing: 8) {
                    if model.listing || model.analyzing || model.reviewing {
                        ProgressView().controlSize(.small)
                    }
                    Text(model.status).font(.callout).foregroundStyle(.secondary)
                }.frame(maxWidth: .infinity, alignment: .leading)
            }
            Divider()
            HStack {
                Button("Open waveform", systemImage: "waveform", action: model.openReview)
                    .disabled(model.selectedID.isEmpty || model.reviewing || model.analyzing || model.listing)
                Spacer()
                Button("Copy prompt", systemImage: "doc.on.doc", action: model.copyPrompt)
                    .buttonStyle(.borderedProminent)
                    .disabled(model.detail?.text.isEmpty ?? true)
            }
        }
        .padding(24).frame(minWidth: 500, minHeight: 390)
        .onAppear { model.refresh() }
    }
}

@main struct PitchApp: App {
    var body: some Scene {
        Window("Pitch", id: "library") { PitchWindow() }
            .defaultSize(width: 680, height: 540)
            .windowResizability(.contentMinSize)
    }
}
