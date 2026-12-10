"""Score benchmark output: word error rate per set, paired bootstrap against a baseline, speed.

    pip install whisper-normalizer
    python score.py BASELINE RESULTS_DIR      # RESULTS_DIR/<engine>.jsonl
"""
import json, os, pathlib, random, statistics, sys
from whisper_normalizer.english import EnglishTextNormalizer

norm = EnglishTextNormalizer()


def edits(a, b):
    """(substitutions, deletions, insertions) turning reference a into hypothesis b."""
    prev = [(j, 0, 0, j) for j in range(len(b) + 1)]
    for i, x in enumerate(a, 1):
        cur = [(i, 0, i, 0)]
        for j, y in enumerate(b, 1):
            c, s, d, n = prev[j - 1]
            best = (c, s, d, n) if x == y else (c + 1, s + 1, d, n)
            c, s, d, n = prev[j]; best = min(best, (c + 1, s, d + 1, n))
            c, s, d, n = cur[j - 1]; best = min(best, (c + 1, s, d, n + 1))
            cur.append(best)
        prev = cur
    return prev[-1][1:]


def pct(x): return f"{100 * x:.2f}%"


def main(baseline, folder):
    data = {}
    for path in sorted(pathlib.Path(folder).rglob("*.jsonl")):
        scored = {}
        for line in path.read_text().splitlines():
            r = json.loads(line)
            ref = norm(r["reference"]).split()
            r["sdi"], r["n"] = edits(ref, norm(r["raw"]).split()), len(ref)
            scored[r["id"]] = r
        data[path.stem] = scored
    if not data: sys.exit("no results")
    sets = [s for s in ("read", "long", "meeting", "accents") if any(r["set"] == s for d in data.values() for r in d.values())]

    def wer(rows): return sum(sum(r["sdi"]) for r in rows) / max(1, sum(r["n"] for r in rows))
    lines = ["| Engine | " + " | ".join(sets) + " | mean of sets | dropped words | vs baseline (95% CI) | median / p90 ms | errors |",
             "|" + "---|" * (len(sets) + 6)]
    rng = random.Random(1)
    for name, d in sorted(data.items(), key=lambda kv: statistics.mean(wer([r for r in kv[1].values() if r["set"] == s]) for s in sets)):
        by = {s: [r for r in d.values() if r["set"] == s] for s in sets}
        allrows = [r for s in sets for r in by[s]]
        base = data.get(baseline)
        delta = "baseline" if name == baseline else f"no {baseline} results"
        if name != baseline and base:
            diffs = []
            for _ in range(1000):
                total = 0
                for s in sets:
                    ids = [r["id"] for r in by[s] if r["id"] in base]
                    pick = rng.choices(ids, k=len(ids))
                    total += wer([d[i] for i in pick]) - wer([base[i] for i in pick])
                diffs.append(total / len(sets))
            diffs.sort()
            delta = f"{100 * statistics.mean(diffs):+.2f} [{100 * diffs[25]:+.2f}, {100 * diffs[974]:+.2f}]"
        ms = sorted(r["sttMs"] for r in allrows)
        dropped = sum(r["sdi"][1] for r in allrows) / sum(r["n"] for r in allrows)
        lines.append(f"| {name} | " + " | ".join(pct(wer(by[s])) for s in sets)
                     + f" | {pct(statistics.mean(wer(by[s]) for s in sets))} | {pct(dropped)} | {delta} | {ms[len(ms)//2]} / {ms[int(len(ms)*.9)]} | {sum(bool(r.get('error')) for r in d.values())} |")
    lines += ["", "Pipeline clips (cleanup + dictionary):", "", "| Engine | clips | cleaned | fell back to raw | dictionary applied when heard |", "|---|---|---|---|---|"]
    for name, d in data.items():
        p = [r for r in d.values() if r["set"] == "pipeline"]
        heard = [r for r in p if r.get("dictionaryHeard")]
        lines.append(f"| {name} | {len(p)} | {sum(r['cleanup'].startswith('Direct') for r in p)} | {sum(bool(r.get('warning')) for r in p)} | {sum(bool(r.get('dictionaryApplied')) for r in heard)}/{len(heard)} |")
    report = "\n".join(lines)
    print(report)
    print("\nWorst clips by words dropped in a row-ish (deletions >= 6):")
    for name, d in data.items():
        for r in sorted(d.values(), key=lambda r: -r["sdi"][1])[:4]:
            if r["sdi"][1] >= 6: print(f"[{name}] {r['id']} del={r['sdi'][1]}/{r['n']}\n   ref: …{r['reference'][-250:]}\n   got: …{r['raw'][-250:]}")
    print("\nPipeline output:")
    for name, d in data.items():
        for r in d.values():
            if r["set"] == "pipeline": print(f"[{name}] {r['id']} {r['cleanup']} {r.get('warning') or ''}\n   raw:  {r['raw'][:300]}\n   text: {r['text'][:300]}")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        open(os.environ["GITHUB_STEP_SUMMARY"], "a").write(report + "\n")
        print(f"::notice title=Speech benchmark vs {baseline}::" + report.replace("%", "%25").replace("\n", "%0A"))


if __name__ == "__main__": main(sys.argv[1], sys.argv[2])
