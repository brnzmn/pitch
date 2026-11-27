import AVFoundation
import Foundation
import SoundAnalysis

struct Cue: Codable {
    let kind: String
    var start: Double
    var end: Double
    var confidence: Double
}

struct Analysis: Codable {
    let duration: Double
    let cues: [Cue]
    // Compact pitched frames [seconds, Hz, dB] from the same 20 ms contour that
    // drives the cues, so callers can measure aligned words without decoding twice.
    let voiced: [[Double]]
}

func round2(_ value: Double) -> Double { (value * 100).rounded() / 100 }

struct Window {
    let start: Double
    let end: Double
    let speech: Double
    let laugh: Double
    let shout: Double
}

final class SoundObserver: NSObject, SNResultsObserving {
    var windows = [Window]()
    var failure: Error?
    let completed = DispatchSemaphore(value: 0)
    let padding: Double
    init(padding: Double) { self.padding = padding }

    func request(_ request: SNRequest, didProduce result: SNResult) {
        guard let result = result as? SNClassificationResult else { return }
        func score(_ labels: [String]) -> Double {
            labels.compactMap { result.classification(forIdentifier: $0)?.confidence }.max() ?? 0
        }
        windows.append(Window(
            start: result.timeRange.start.seconds - padding, end: result.timeRange.end.seconds - padding,
            speech: score(["speech"]),
            laugh: score(["laughter", "snicker", "chuckle_chortle", "belly_laugh"]),
            shout: score(["shout", "yell"])
        ))
    }

    func requestDidComplete(_ request: SNRequest) { completed.signal() }
    func request(_ request: SNRequest, didFailWithError error: Error) {
        failure = error
        completed.signal()
    }
}

func soundWindows(_ url: URL) throws -> [Window] {
    let file = try AVAudioFile(forReading: url, commonFormat: .pcmFormatFloat32, interleaved: false)
    let format = file.processingFormat
    let analyzer = SNAudioStreamAnalyzer(format: format)
    let request = try SNClassifySoundRequest(classifierIdentifier: .version1)
    request.windowDuration = CMTime(seconds: 1, preferredTimescale: 16000)
    request.overlapFactor = 0.75
    // Padding gives the model a complete window even at the edges of a one-word clip.
    let padFrames = AVAudioFrameCount(format.sampleRate * 0.75)
    let observer = SoundObserver(padding: Double(padFrames) / format.sampleRate)
    try analyzer.add(request, withObserver: observer)
    guard let pad = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: padFrames),
          let zero = pad.floatChannelData else { throw AnalyzerError("Cannot allocate audio buffer.") }
    pad.frameLength = padFrames
    for channel in 0..<Int(format.channelCount) {
        zero[channel].initialize(repeating: 0, count: Int(padFrames))
    }
    analyzer.analyze(pad, atAudioFramePosition: 0)
    var position = AVAudioFramePosition(padFrames)
    while file.framePosition < file.length {
        // A stream analyzer may process buffers asynchronously. Each buffer has a single owner.
        guard let chunk = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: 32768) else {
            throw AnalyzerError("Cannot allocate audio buffer.")
        }
        try file.read(into: chunk)
        guard chunk.frameLength > 0 else { break }
        analyzer.analyze(chunk, atAudioFramePosition: position)
        position += AVAudioFramePosition(chunk.frameLength)
    }
    analyzer.analyze(pad, atAudioFramePosition: position)
    analyzer.completeAnalysis()
    observer.completed.wait()
    if let error = observer.failure { throw error }
    return observer.windows
}

func appendMerged(_ cue: Cue, to cues: inout [Cue], gap: Double = 0) {
    if let last = cues.last, last.kind == cue.kind, last.end + gap >= cue.start {
        cues[cues.count - 1].end = max(last.end, cue.end)
        cues[cues.count - 1].confidence = max(last.confidence, cue.confidence)
    } else {
        cues.append(cue)
    }
}

func classEvents(_ windows: [Window], kind: String, score: KeyPath<Window, Double>,
                 threshold: Double, duration: Double) -> [Cue] {
    var cues = [Cue]()
    for window in windows where window[keyPath: score] >= threshold {
        let start = max(0, window.start)
        let end = min(window.end, duration)
        guard end > start else { continue }
        appendMerged(Cue(kind: kind, start: start, end: end, confidence: window[keyPath: score]), to: &cues)
    }
    return cues
}

struct Frame {
    let time: Double
    let level: Double
    let brightness: Double
    let fundamentalShare: Double
    let pitch: Double?
}

// Acoustic comparisons use this recording's own levels and voiced segments.
// Average source samples into a 4 kHz mono signal for measuring pitch and timing.
func monoContour(_ file: AVAudioFile) throws -> [Double] {
    let format = file.processingFormat
    guard let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: 16384) else {
        throw AnalyzerError("Unsupported audio format.")
    }
    var result = [Double]()
    var sum = 0.0, count = 0, phase = 0.0
    while file.framePosition < file.length {
        try file.read(into: buffer)
        guard buffer.frameLength > 0, let data = buffer.floatChannelData else { break }
        for index in 0..<Int(buffer.frameLength) {
            var sample = 0.0
            for channel in 0..<Int(format.channelCount) { sample += Double(data[channel][index]) }
            sum += sample / Double(format.channelCount)
            count += 1
            phase += 4000
            if phase >= format.sampleRate {
                result.append(sum / Double(count))
                phase -= format.sampleRate
                sum = 0
                count = 0
            }
        }
    }
    return result
}

func frames(_ samples: [Double]) -> [Frame] {
    let width = 160, hop = 80, maxLag = 64
    guard samples.count >= width else { return [] }
    var result = [Frame]()
    var block = Array(repeating: 0.0, count: width)
    var correlations = Array(repeating: 0.0, count: maxLag + 1)
    for offset in stride(from: 0, through: samples.count - width, by: hop) {
        let slice = samples[offset..<offset + width]
        let mean = slice.reduce(0, +) / Double(width)
        var energy = 0.0
        for i in block.indices {
            block[i] = samples[offset + i] - mean
            energy += block[i] * block[i]
        }
        var upperBand = 0.0
        for i in 1..<width {
            let step = block[i] - block[i - 1]
            upperBand += step * step
        }
        let brightness = 10 * log10(max(1e-12, upperBand) / max(1e-12, energy))
        let db = 10 * log10(max(1e-12, energy / Double(width)))
        var pitch: Double?
        var fundamentalShare = 0.0
        if db > -64 {
            for lag in 7...maxLag {
                var cross = 0.0, left = 0.0, right = 0.0
                for i in 0..<(width - lag) {
                    let a = block[i], b = block[i + lag]
                    cross += a * b
                    left += a * a
                    right += b * b
                }
                correlations[lag] = cross / max(1e-14, sqrt(left * right))
            }
            let threshold = max(0.77, (correlations[7...maxLag].max() ?? 1) * 0.93)
            if let lag = (8..<maxLag).first(where: {
                correlations[$0] >= threshold && correlations[$0] > correlations[$0 - 1]
                    && correlations[$0] >= correlations[$0 + 1]
            }) {
                pitch = 4000 / Double(lag)
                // How prominent the fundamental is relative to the whole voiced frame.
                // Harder vocal-fold closure strengthens upper harmonics. Multiplying
                // microphone gain scales numerator and denominator by the same factor.
                let coefficient = 2 * cos(2 * Double.pi / Double(lag))
                var previous = 0.0, older = 0.0
                for value in block {
                    let current = value + coefficient * previous - older
                    older = previous
                    previous = current
                }
                let fundamental = previous * previous + older * older - coefficient * previous * older
                fundamentalShare = 10 * log10(max(1e-9, 2 * fundamental / (energy * Double(width))))
            }
        }
        result.append(Frame(time: Double(offset + width / 2) / 4000, level: db, brightness: brightness, fundamentalShare: fundamentalShare, pitch: pitch))
    }
    return result
}

func percentile(_ values: [Double], _ fraction: Double) -> Double {
    let sorted = values.sorted()
    return sorted[Int(Double(sorted.count - 1) * fraction)]
}

struct VoiceReference {
    let brightness: Double
    let fundamentalShare: Double
    let pitch: Double

    init?(_ frames: [Frame], normalRange: Bool = false) {
        let pitched = frames.filter { $0.pitch != nil }
        guard pitched.count >= 12 else { return nil }
        // Discard the low-energy tails of voiced segments. A file with more
        // silences or consonants should have a comparable normal-voice reference.
        let floor = percentile(pitched.map { $0.level }, 0.8) - 18
        let voiced = pitched.filter { $0.level >= floor }
        guard voiced.count >= 9 else { return nil }
        // Compare a typical candidate with the expressive part of the neutral
        // reference. One unusually bright vowel in ordinary speech is common.
        let upper = normalRange ? 0.70 : 0.50
        brightness = percentile(voiced.map { $0.brightness }, upper)
        fundamentalShare = percentile(voiced.map { $0.fundamentalShare }, 1 - upper)
        pitch = percentile(voiced.compactMap { $0.pitch }, upper)
    }
}

func calibration() -> VoiceReference? {
    let url: URL
    if let override = ProcessInfo.processInfo.environment["PITCH_NEUTRAL_REFERENCE"] {
        guard !override.isEmpty else { return nil }
        url = URL(fileURLWithPath: override)
    } else {
        url = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/Pitch/calibration/normal.wav")
    }
    guard FileManager.default.fileExists(atPath: url.path),
          let file = try? AVAudioFile(forReading: url, commonFormat: .pcmFormatFloat32, interleaved: false),
          file.processingFormat.sampleRate >= 4000,
          Double(file.length) / file.processingFormat.sampleRate <= 30,
          let contour = try? monoContour(file) else { return nil }
    return VoiceReference(frames(contour), normalRange: true)
}

func effortEvents(_ frames: [Frame], voiced: [Bool], reference: VoiceReference?) -> [Cue] {
    var candidates = [Cue]()
    let width = min(46, frames.count)
    guard width >= 26 else { return [] }
    for start in stride(from: 0, through: frames.count - width, by: 6) {
        let indexes = (start..<(start + width)).filter { voiced[$0] }
        guard indexes.count >= 15, let first = indexes.first, let last = indexes.last,
              last - first >= 20,
              let segment = VoiceReference(indexes.map { frames[$0] }) else { continue }
        let normal: VoiceReference
        if let reference { normal = reference }
        else {
            // Without a personal reference compare only to earlier speech from this take.
            let end = start - 12
            guard end >= 65 else { continue }
            let baseline = (max(0, end - 225)..<end).filter { voiced[$0] }
            guard baseline.count >= 45,
                  let comparison = VoiceReference(baseline.map { frames[$0] }, normalRange: true) else { continue }
            normal = comparison
        }
        let rise = 12 * log2(segment.pitch / normal.pitch)
        let brighter = segment.brightness - normal.brightness
        // Compare the balance between the fundamental and its upper harmonics.
        // Recording gain alone cannot change these ratios or pitch. A raised
        // syllable can brighten briefly, so require a sustained change in both
        // the source spectrum and the spectral balance across the whole segment.
        let harmonicShift = normal.fundamentalShare - segment.fundamentalShare
        let strongUpperHarmonics = segment.fundamentalShare <= -10 && harmonicShift >= 5
        let spectralShift = brighter >= 2.6 && segment.brightness >= -3
        let pitchAndTimbre = rise >= 4 && rise < 13 && brighter >= 1.6
        if strongUpperHarmonics && (spectralShift || pitchAndTimbre) {
            appendMerged(Cue(kind: "shout", start: frames[first].time,
                             end: frames[last].time, confidence: 0.75), to: &candidates, gap: 0.14)
        }
    }
    return candidates.filter { $0.end - $0.start >= 0.50 }
}

func acousticEvents(_ frames: [Frame], windows: [Window], reference: VoiceReference?) -> [Cue] {
    guard !frames.isEmpty else { return [] }
    // SoundAnalysis gates the contour measures to speech. A click, a pure tone or
    // a laugh window is insufficient evidence of emphasis, a pause or a question.
    let speechWindows = windows.filter { $0.speech >= 0.5 && $0.laugh < 0.35 && $0.shout < 0.35 }
    guard !speechWindows.isEmpty else { return [] }
    var windowIndex = 0
    var voiced = Array(repeating: false, count: frames.count)
    for i in frames.indices {
        let t = frames[i].time
        while windowIndex < speechWindows.count && speechWindows[windowIndex].end < t { windowIndex += 1 }
        voiced[i] = windowIndex < speechWindows.count && speechWindows[windowIndex].start <= t && frames[i].pitch != nil
    }
    let voiceLevels = frames.indices.compactMap { voiced[$0] ? frames[$0].level : nil }
    guard voiceLevels.count >= 8 else { return [] }
    let normalLevel = percentile(voiceLevels, 0.5)
    let silenceFloor = max(-64, normalLevel - 25)
    var pauses = [Cue](), emphasis = [Cue](), rises = [Cue]()
    var lastVoiced: Int?, silenceStart: Int?
    for i in frames.indices {
        if frames[i].level < silenceFloor {
            if silenceStart == nil { silenceStart = i }
        } else if let start = silenceStart {
            let nearEnd = min(i + 12, voiced.count)
            if let previous = lastVoiced, start - previous <= 12, i - start >= 36,
               voiced[i..<nearEnd].contains(true) {
                pauses.append(Cue(kind: "pause", start: frames[start].time, end: frames[i].time, confidence: 0.85))
            }
            silenceStart = nil
        }
        if voiced[i] { lastVoiced = i }
    }

    // A rising contour has to persist across three consecutive voiced subwindows.
    // Reject large jumps, a common signature of octave errors.
    let span = 12
    if frames.count > span {
        for i in stride(from: 0, through: frames.count - span, by: 3) {
            var band = [Double]()
            for start in [i, i + 4, i + 8] {
                let pitches = (start..<(start + 4)).compactMap { voiced[$0] ? frames[$0].pitch : nil }
                if pitches.count >= 3 { band.append(percentile(pitches, 0.5)) }
            }
            guard band.count == 3 else { continue }
            let step1 = 12 * log2(band[1] / band[0]), step2 = 12 * log2(band[2] / band[1])
            if step1 >= 0.7 && step2 >= 0.7 && step1 <= 5 && step2 <= 5 && step1 + step2 >= 4.5 {
                appendMerged(Cue(kind: "rising_pitch", start: frames[i].time,
                                 end: frames[i + span - 1].time, confidence: 0.8), to: &rises)
            }
        }
    }

    for i in stride(from: 20, to: frames.count - 6, by: 3) {
        let baseline = (max(0, i - 70)..<(i - 4)).filter { voiced[$0] }
        let peak = (i..<(i + 6)).filter { voiced[$0] }
        guard baseline.count >= 15, peak.count >= 5 else { continue }
        let peakPitch = percentile(peak.compactMap { frames[$0].pitch }, 0.5)
        let basePitch = percentile(baseline.compactMap { frames[$0].pitch }, 0.5)
        let change = 12 * log2(peakPitch / basePitch)
        let gain = percentile(peak.map { frames[$0].level }, 0.5)
                 - percentile(baseline.map { frames[$0].level }, 0.5)
        if change >= 4 && change <= 9 && gain >= 8 {
            appendMerged(Cue(kind: "emphasis", start: frames[i].time, end: frames[i + 5].time,
                             confidence: 0.8), to: &emphasis, gap: 0.06)
        }
    }
    return pauses + emphasis + rises + effortEvents(frames, voiced: voiced, reference: reference)
}

struct AnalyzerError: LocalizedError {
    let message: String
    init(_ message: String) { self.message = message }
    var errorDescription: String? { message }
}

func analyze(_ url: URL) throws -> Analysis {
    let file = try AVAudioFile(forReading: url, commonFormat: .pcmFormatFloat32, interleaved: false)
    let rate = file.processingFormat.sampleRate
    guard rate >= 4000, file.length > 0 else { throw AnalyzerError("Audio must contain samples at 4 kHz or above.") }
    let duration = Double(file.length) / rate
    let windows = try soundWindows(url)
    let laughter = classEvents(windows, kind: "laughter", score: \.laugh, threshold: 0.65, duration: duration)
    let shouts = classEvents(windows, kind: "shout", score: \.shout, threshold: 0.65, duration: duration)
    let measured = frames(try monoContour(file))
    let contour = acousticEvents(measured, windows: windows, reference: calibration())
    var allShouts = [Cue]()
    for cue in (shouts + contour.filter { $0.kind == "shout" }).sorted(by: { $0.start < $1.start }) {
        appendMerged(cue, to: &allShouts)
    }
    return Analysis(duration: duration, cues: (laughter + allShouts + contour.filter { $0.kind != "shout" }).sorted {
        ($0.start, $0.end, $0.kind) < ($1.start, $1.end, $1.kind)
    }, voiced: measured.compactMap { frame in
        frame.pitch.map { [round2(frame.time), ($0 * 10).rounded() / 10, (frame.level * 10).rounded() / 10] }
    })
}

do {
    guard CommandLine.arguments.count == 2 else { throw AnalyzerError("Usage: pitch-analyze RECORDING.wav") }
    let output = try analyze(URL(fileURLWithPath: CommandLine.arguments[1]))
    let encoder = JSONEncoder()
    encoder.outputFormatting = [.sortedKeys]
    FileHandle.standardOutput.write(try encoder.encode(output))
    FileHandle.standardOutput.write(Data("\n".utf8))
} catch {
    FileHandle.standardError.write(Data(("pitch-analyze: " + error.localizedDescription + "\n").utf8))
    exit(1)
}
