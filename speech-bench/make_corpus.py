"""Build a small corpus of real human English speech: 16 kHz mono WAVs plus manifest.json.

    pip install datasets soundfile numpy scipy
    python make_corpus.py OUT_DIR

Sets (selection is deterministic, so every engine and every run hears the same clips):
  read      LibriSpeech test-other: many speakers, harder acoustics
  long      LibriSpeech test-clean joined to 30-60 s per chapter: crosses the model's windows
  meeting   AMI headset mics: spontaneous speech with fillers and restarts
  accents   Irish/Scottish/Welsh/Northern English speakers
  pipeline  a few LibriSpeech/AMI clips, run with cleanup and the dictionary switched on
"""
import io, json, math, os, pathlib, sys
from collections import defaultdict

import numpy as np
import soundfile as sf
from datasets import Audio, load_dataset
from scipy.signal import resample_poly

out = pathlib.Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
manifest = []


def rows(name, config, split):
    data = load_dataset(name, config, split=split, streaming=True).cast_column("audio", Audio(decode=False))
    for row in data:
        yield row


def samples(row):
    audio, rate = sf.read(io.BytesIO(row["audio"]["bytes"]), dtype="float32")
    if audio.ndim > 1: audio = audio.mean(axis=1)
    if rate != 16000:
        g = math.gcd(rate, 16000)
        audio = resample_poly(audio, 16000 // g, rate // g).astype("float32")
    return audio


def add(set_name, audio, text):
    ident = f"{set_name}-{sum(m['set'] == set_name for m in manifest):03d}"
    sf.write(out / f"{ident}.wav", audio, 16000, subtype="PCM_16")
    manifest.append(dict(id=ident, set=set_name, wav=f"{ident}.wav", text=text.strip()))


# read
per = defaultdict(int)
for row in rows("openslr/librispeech_asr", "other", "test"):
    if per[row["speaker_id"]] >= 4: continue
    audio = samples(row)
    if not 3 <= len(audio) / 16000 <= 30: continue
    per[row["speaker_id"]] += 1
    if per[row["speaker_id"]] == 4 and sum(m["set"] == "pipeline" for m in manifest) < 4:
        add("pipeline", audio, row["text"])
    else:
        add("read", audio, row["text"])

# long
done, key, parts, texts = set(), None, [], []
for row in rows("openslr/librispeech_asr", "clean", "test"):
    k = (row["speaker_id"], row["chapter_id"])
    if k[0] in done: continue
    if k != key: key, parts, texts = k, [], []
    parts += [samples(row), np.zeros(4800, "float32")]; texts.append(row["text"])
    seconds = sum(map(len, parts)) / 16000
    if seconds > 60: parts, texts = [], []
    elif seconds >= 30:
        add("long", np.concatenate(parts), " ".join(texts)); done.add(k[0])

# meeting
per = defaultdict(int)
for row in rows("edinburghcstr/ami", "ihm", "test"):
    seconds = row["end_time"] - row["begin_time"]
    if not 4 <= seconds <= 30 or len(row["text"].split()) < 8 or per[row["speaker_id"]] >= 9: continue
    per[row["speaker_id"]] += 1
    audio = samples(row)
    if per[row["speaker_id"]] == 9 and sum(m["set"] == "pipeline" for m in manifest) < 8:
        add("pipeline", audio, row["text"])
    else:
        add("meeting", audio, row["text"])

# accents
for config in ["irish_male", "scottish_female", "scottish_male", "welsh_female", "welsh_male", "northern_female"]:
    per = defaultdict(int); n = 0
    for row in rows("ylacombe/english_dialects", config, "train"):
        if per[row["speaker_id"]] >= 3: continue
        audio = samples(row)
        if len(audio) < 3 * 16000: continue
        per[row["speaker_id"]] += 1; n += 1
        add("accents", audio, row["text"])
        if n == 15: break

(out / "manifest.json").write_text(json.dumps(manifest, indent=1))
for s in dict.fromkeys(m["set"] for m in manifest):
    ms = [m for m in manifest if m["set"] == s]
    print(s, len(ms), "clips", sum(len(m["text"].split()) for m in ms), "words")

# Everything is on disk. Streaming `datasets` threads can abort a normal interpreter exit.
sys.stdout.flush()
os._exit(0)
