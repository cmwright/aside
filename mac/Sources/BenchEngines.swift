// Candidate speech engines for the speech benchmark (speech-bench/README.md). Compiled only
// into a project generated from mac/speech-bench.yml; the shipping app never contains this.
#if SPEECH_BENCH
import FluidAudio
import Foundation

enum BenchEngines {
    typealias Transcribe = @Sendable ([Float]) async throws -> String

    static func make(_ name: String) async throws -> Transcribe {
        switch name {
        case "v2": return try await parakeet(.v2)
        case "v3": return try await parakeet(.v3)
        case "ultra": return try await parakeet(.ultra)
        case "bark3clean": return try await parakeet(.bark3Clean)
        case "unified":
            let manager = UnifiedAsrManager()
            try await manager.loadModels()
            return { try await manager.transcribe($0) }
        case "cohere-nano", "cohere-nano-clean":
            let root = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
                .appendingPathComponent("FluidAudio/Models", isDirectory: true)
            let repo = Repo.cohereTranscribe2NanoCoreml
            try await ModelHub.download(repo, to: root, variant: "base")
            let directory = root.appendingPathComponent(repo.folderName, isDirectory: true)
            let models = try await CoherePipeline.loadModels(
                encoderDir: directory, decoderDir: directory, vocabDir: directory,
                model: .transcribe2Nano, wordTimestamps: false)
            let pipeline = CoherePipeline()
            let clean = name.hasSuffix("-clean")
            return { samples in
                try await pipeline.transcribeLong(
                    audio: samples, models: models, language: .english,
                    transcriptMode: clean ? .clean : .verbatim).text
            }
        default:
            throw LocalTranscriberError.modelUnavailable("unknown benchmark engine \(name)")
        }
    }

    private static func parakeet(_ version: AsrModelVersion) async throws -> Transcribe {
        let engine = ParakeetEngine(version: version)
        try await engine.load(onDownload: { _ in }, onLoad: { _ in })
        return { try await engine.transcribe($0) }
    }
}
#endif
