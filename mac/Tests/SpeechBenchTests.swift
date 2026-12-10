import AVFoundation
import XCTest
@testable import Aside

/// Recorded human speech through the real pipeline: 48 kHz microphone-shaped buffers →
/// PCMSink → WAV → DictationPipeline (speech, cleanup, dictionary). Writes one JSON line per
/// clip; speech-bench/score.py turns them into word error rates. Skipped unless
/// SPEECH_BENCH_CORPUS is set. See speech-bench/README.md.
final class SpeechBenchTests: XCTestCase {
    private struct Clip: Decodable { var id: String; var set: String; var wav: String; var text: String }
    private struct Row: Encodable {
        var id: String, set: String, reference: String, raw: String, text: String
        var seconds: Double, sttMs: Int, cleanupMs: Int
        var cleanup: String
        var warning: String? = nil
        var error: String? = nil
        var dictionaryHeard: Bool? = nil
        var dictionaryApplied: Bool? = nil
    }

    @MainActor
    func testHumanSpeechThroughThePipeline() async throws {
        let env = ProcessInfo.processInfo.environment
        guard let corpusPath = env["SPEECH_BENCH_CORPUS"] else { throw XCTSkip("SPEECH_BENCH_CORPUS is not set") }
        let corpus = URL(fileURLWithPath: corpusPath, isDirectory: true)
        let out = URL(fileURLWithPath: try XCTUnwrap(env["SPEECH_BENCH_OUT"]))
        let engineName = env["SPEECH_BENCH_ENGINE"] ?? "production"
        let cleanupModel = env["SPEECH_BENCH_OLLAMA_MODEL"] ?? ""
        let clips = try JSONDecoder().decode([Clip].self, from: Data(contentsOf: corpus.appendingPathComponent("manifest.json")))
        XCTAssertFalse(clips.isEmpty)

        var pipeline = DictationPipeline()
        pipeline.cleanupAttemptSeconds = 120 // CI machines run the cleanup model on the CPU
        let loadStarted = Date()
        if engineName == "production" {
            // Exactly what the app does, including the model it ships with.
            LocalTranscriber.shared.prepare()
            _ = try? await LocalTranscriber.shared.transcribe(pcm16: Data(count: 64_000))
            XCTAssertEqual(LocalTranscriber.shared.state, .ready)
        } else {
            #if SPEECH_BENCH
            let transcribe = try await BenchEngines.make(engineName)
            pipeline.localSpeech = { try await transcribe(LocalTranscriber.floatSamples(fromPCM16: WAV.pcm16(fromFile: $0))) }
            #else
            XCTFail("engine \(engineName) needs a project generated from speech-bench.yml")
            return
            #endif
        }
        print("BENCH \(engineName) loaded in \(Int(Date().timeIntervalSince(loadStarted))) s")

        // Warm up so the first scored clip does not pay for Core ML's first prediction.
        _ = try? await pipeline.run(audio: try Self.record(corpus.appendingPathComponent(clips[0].wav)),
                                    plan: Self.plan(cleanupModel: "", entries: []))

        var lines = Data()
        var failures = 0
        for clip in clips {
            let audio = try Self.record(corpus.appendingPathComponent(clip.wav))
            let cleaned = !cleanupModel.isEmpty && clip.set == "pipeline"
            // A made-up spelling for a word the speaker really says, so a hit is unambiguous.
            let term = clip.set == "pipeline" ? clip.text.lowercased().split(separator: " ").map(String.init)
                .filter { $0.count >= 6 && $0.allSatisfy(\.isLetter) }.max { $0.count < $1.count } : nil
            let marker = term.map { "Zq" + $0 }
            let entries = term.map { [DictionaryEntry(term: $0, replacement: marker)] } ?? []
            var row = Row(id: clip.id, set: clip.set, reference: clip.text, raw: "", text: "",
                          seconds: WAV.duration(ofPCM16: audio.count - 44), sttMs: 0, cleanupMs: 0, cleanup: "none")
            do {
                let result = try await pipeline.run(audio: audio, plan: Self.plan(cleanupModel: cleaned ? cleanupModel : "", entries: entries))
                row.raw = result.raw; row.text = result.text
                row.sttMs = result.sttMs; row.cleanupMs = result.cleanupMs
                row.cleanup = result.cleanupLabel; row.warning = result.warning
                if let term, let marker {
                    let heard = result.raw.range(of: "\\b\(term)\\b", options: [.regularExpression, .caseInsensitive]) != nil
                    row.dictionaryHeard = heard
                    row.dictionaryApplied = result.text.contains(marker)
                }
            } catch {
                failures += 1
                row.error = String(describing: error)
            }
            lines.append(try JSONEncoder().encode(row))
            lines.append(0x0A)
        }
        try lines.write(to: out)
        XCTAssertEqual(failures, 0, "clips that threw")
    }

    @MainActor
    private static func plan(cleanupModel: String, entries: [DictionaryEntry]) -> DictationPlan {
        let name = "aside.speechbench.\(UUID())"
        let defaults = UserDefaults(suiteName: name)!
        defer { defaults.removePersistentDomain(forName: name) }
        let settings = AppSettings(defaults: defaults)
        settings.transcriptionMode = .local
        settings.cleanupEngine = .direct
        settings.directChatProvider = ProviderPreset.ollama.id
        settings.directChatModel = cleanupModel
        settings.cleanup = cleanupModel.isEmpty ? .none : .medium
        return DictationPlan(settings: settings, entries: entries)
    }

    /// What the recorder would have captured: the clip as 48 kHz Float buffers, then the
    /// 400 ms the app keeps listening after the key is released.
    private static func record(_ url: URL) throws -> Data {
        let file = try AVAudioFile(forReading: url)
        let source = try XCTUnwrap(AVAudioPCMBuffer(pcmFormat: file.processingFormat, frameCapacity: AVAudioFrameCount(file.length)))
        try file.read(into: source)
        let mic = try XCTUnwrap(AVAudioFormat(standardFormatWithSampleRate: 48_000, channels: 1))
        let converter = try XCTUnwrap(AVAudioConverter(from: source.format, to: mic))
        let frames = AVAudioFrameCount(Double(source.frameLength) * 48_000 / source.format.sampleRate) + 4096
        let up = try XCTUnwrap(AVAudioPCMBuffer(pcmFormat: mic, frameCapacity: frames))
        final class Feed: @unchecked Sendable { var done = false }
        let feed = Feed()
        nonisolated(unsafe) let input = source
        var error: NSError?
        converter.convert(to: up, error: &error) { _, status in
            if feed.done { status.pointee = .endOfStream; return nil }
            feed.done = true
            status.pointee = .haveData
            return input
        }
        if let error { throw error }

        let sink = PCMSink()
        sink.beginCapture()
        let total = Int(up.frameLength), tail = Int(48_000 * 0.4), chunk = 4096
        var at = 0
        while at < total + tail {
            let count = min(chunk, total + tail - at)
            let buffer = try XCTUnwrap(AVAudioPCMBuffer(pcmFormat: mic, frameCapacity: AVAudioFrameCount(count)))
            buffer.frameLength = AVAudioFrameCount(count)
            for i in 0..<count { buffer.floatChannelData![0][i] = at + i < total ? up.floatChannelData![0][at + i] : 0 }
            sink.append(buffer)
            at += count
        }
        return WAV.file(pcm16: sink.endCapture())
    }
}
