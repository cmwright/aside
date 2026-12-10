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
`engines` to choose models (with `spec: speech-bench.yml` for any but `production`); the names are in `mac/Sources/BenchEngines.swift`, and
`production` is whatever the app ships.

Not covered: the microphone, inserting text, Apple's cleanup model, the iPhone, languages
other than English. Timings from hosted Macs are not what a real Mac does.

Parakeet can also be run on one Mac: make the corpus with `make_corpus.py`, then run
`SpeechBenchTests` with the `TEST_RUNNER_SPEECH_BENCH_*` variables the workflow sets.

## Why Aside uses Parakeet Ultra (December 2026)

Word error rate, 392 clips. "Before" is Parakeet v3 on FluidAudio 0.15.6; the rest are 0.18.6.

| Model | read | long | meeting | accents | mean | words dropped |
|---|---|---|---|---|---|---|
| Before | 3.98% | 6.26% | 9.07% | 3.85% | 5.79% | 2.56% |
| v3 | 3.76% | 3.35% | 8.30% | 3.85% | 4.81% | 1.36% |
| **Ultra** | 3.76% | 1.90% | 7.65% | 3.76% | 4.27% | 0.91% |
| Unified (English only) | 3.68% | 1.79% | 7.42% | 3.93% | 4.21% | 1.14% |
| Cohere Nano (2.8x slower) | 3.94% | 1.45% | 7.69% | 3.76% | 4.21% | 0.92% |

Ultra against before: -1.51 points, 95% interval -2.50 to -0.72. Ultra against v3 on 0.18.6:
-0.56, interval -1.26 to +0.01, so much of the gain is the library upgrade.
