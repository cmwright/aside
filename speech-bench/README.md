# Speech benchmark

Real human recordings through Aside's own code, to compare on-device speech models.

Each clip is resampled to 48 kHz, fed in microphone-sized buffers to the app's `PCMSink`,
wrapped by `WAV.file` and run through `DictationPipeline`. Eight clips also go through
cleanup (a local Ollama model) and a dictionary replacement.

| Set | Source | What it covers |
|---|---|---|
| read | LibriSpeech test-other | short read sentences, harder speakers |
| long | LibriSpeech test-clean, joined to 30-60 s | long dictations, words lost at window seams |
| meeting | AMI headset microphones | spontaneous speech, hesitations |
| accents | english_dialects | British and Irish accents |
| pipeline | a few of the above | cleanup and dictionary |

`.github/workflows/speech-bench.yml` runs it on a hosted Apple Silicon Mac when a `claude/**`
branch changes the relevant files, or by hand. The score job's log has word error rates, 95%
intervals against a baseline, dropped words and every pipeline result. Edit the matrix's
`engines` to choose models; the names are in `mac/Sources/BenchEngines.swift`, and
`production` is whatever the app ships.

Not covered: the microphone, inserting text, Apple's cleanup model, the iPhone, languages
other than English. Timings from hosted Macs are not what a real Mac does.

Parakeet can also be run on one Mac: make the corpus with `make_corpus.py`, then run
`SpeechBenchTests` with the `TEST_RUNNER_SPEECH_BENCH_*` variables the workflow sets.
