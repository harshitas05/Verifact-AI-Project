# evaluate.py
#
# Runs every claim in eval_claims.csv through the verification pipeline and
# measures how often the predicted status matches the true label.
#
# Run from the backend folder (venv active):
#   python evaluate.py --limit 5     (small trial run, about 5 Tavily credits)
#   python evaluate.py               (all claims)
#
# Search results are cached in search_cache.json, so repeating a run gives
# identical evidence and costs no extra credits.
# Delete search_cache.json to force fresh searches.
#
# Outputs (in the backend folder):
#   eval_report.txt   - summary + failures (copy this text)
#   eval_results.csv  - one row per claim

import argparse
import csv
import os
import statistics
import time
from datetime import datetime

import verify

verify.CACHE_ENABLED = True

HERE = os.path.dirname(os.path.abspath(__file__))
CLAIMS_FILE = os.path.join(HERE, "eval_claims.csv")
RESULTS_FILE = os.path.join(HERE, "eval_results.csv")
REPORT_FILE = os.path.join(HERE, "eval_report.txt")

LABELS = ["SUPPORTED", "CONTRADICTED", "INSUFFICIENT_EVIDENCE"]
PREDICTIONS = LABELS + ["ERROR"]


def safe_print(text):
    try:
        print(text)
    except UnicodeEncodeError:
        print(text.encode("ascii", "replace").decode("ascii"))


def safe_div(a, b):
    return a / b if b else 0.0


def pct(x):
    return f"{x * 100:.1f}%"


# ============================================================
# LOAD CLAIMS
# ============================================================

def load_claims(limit=None):

    with open(CLAIMS_FILE, newline="", encoding="utf-8") as f:
        items = list(csv.DictReader(f))

    if limit:
        # take a spread across the file, not just the first rows
        step = max(1, len(items) // limit)
        items = items[::step][:limit]

    return items


# ============================================================
# RUN ONE CLAIM
# ============================================================

def run_one(item):

    hits_before = verify.CACHE_STATS["hits"]
    misses_before = verify.CACHE_STATS["misses"]

    start = time.perf_counter()

    try:
        result = verify.verify_claim(item["claim"])
        predicted = result["status"]
    except Exception as e:
        result = None
        predicted = "ERROR"
        print("  ERROR:", e)

    latency = time.perf_counter() - start

    sources = result["sources"] if result else []

    topic = (item.get("topic") or "").strip().lower()

    if topic:
        retrieval_hit = any(
            topic in (s.get("evidence_sentence", "") + " " + s.get("title", "")).lower()
            for s in sources
        )
    else:
        retrieval_hit = None

    return {
        "claim": item["claim"],
        "category": item["category"],
        "label": item["label"],
        "predicted": predicted,
        "correct": predicted == item["label"],
        "latency_s": round(latency, 2),
        "live_searches": verify.CACHE_STATS["misses"] - misses_before,
        "cached_searches": verify.CACHE_STATS["hits"] - hits_before,
        "retrieval_hit": retrieval_hit,
        "votes_for": result["supporting_sources"] if result else 0,
        "votes_against": result["contradicting_sources"] if result else 0,
        "sources": sources,
    }


# ============================================================
# METRICS
# ============================================================

def class_metrics(rows, cls):

    tp = sum(1 for r in rows if r["label"] == cls and r["predicted"] == cls)
    fp = sum(1 for r in rows if r["label"] != cls and r["predicted"] == cls)
    fn = sum(1 for r in rows if r["label"] == cls and r["predicted"] != cls)

    precision = safe_div(tp, tp + fp)
    recall = safe_div(tp, tp + fn)
    f1 = safe_div(2 * precision * recall, precision + recall)

    return {"tp": tp, "fp": fp, "fn": fn, "support": tp + fn,
            "precision": precision, "recall": recall, "f1": f1}


def build_report(rows):

    lines = []
    add = lines.append

    total = len(rows)
    correct = sum(1 for r in rows if r["correct"])
    errors = sum(1 for r in rows if r["predicted"] == "ERROR")

    per_class = {cls: class_metrics(rows, cls) for cls in LABELS}
    macro_f1 = statistics.mean(per_class[c]["f1"] for c in LABELS)

    add("VERIFACT AI - EVALUATION REPORT")
    add("=" * 60)
    add(f"Run time : {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    add(f"Claims   : {total}")
    add(f"Settings : MAX_SOURCES={verify.MAX_SOURCES}, "
        f"NLI_CONFIDENCE_THRESHOLD={verify.NLI_CONFIDENCE_THRESHOLD}, "
        f"SUPPORTED_THRESHOLD={verify.SUPPORTED_THRESHOLD}, "
        f"STRIP_LIFESPANS={verify.STRIP_LIFESPANS}, "
        f"RELEVANCE_GATE={verify.RELEVANCE_GATE}, "
        f"STRICT_FALLBACK={verify.STRICT_FALLBACK}")
    add(f"Searches : {verify.CACHE_STATS['misses']} live, "
        f"{verify.CACHE_STATS['hits']} from cache")
    add("Note     : small hand-made claim set, not a benchmark. Do not")
    add("           generalise these numbers beyond this set.")
    add("")

    add("OVERALL")
    add(f"  Accuracy : {correct}/{total} = {pct(safe_div(correct, total))}")
    add(f"  Macro F1 : {pct(macro_f1)}")
    if errors:
        add(f"  Pipeline errors (counted as wrong): {errors}")
    add("")

    add("PER CLASS  (that class treated as the positive class)")
    add(f"  {'class':24s}{'support':>8s}{'precision':>11s}{'recall':>9s}{'F1':>9s}")
    for cls in LABELS:
        m = per_class[cls]
        add(f"  {cls:24s}{m['support']:>8d}{pct(m['precision']):>11s}"
            f"{pct(m['recall']):>9s}{pct(m['f1']):>9s}")
    add("")

    m = per_class["CONTRADICTED"]
    add("HALLUCINATION DETECTION  (positive = CONTRADICTED)")
    add(f"  Precision : {pct(m['precision'])}  "
        f"({m['tp']} of {m['tp'] + m['fp']} flagged claims were really false)")
    add(f"  Recall    : {pct(m['recall'])}  "
        f"({m['tp']} of {m['tp'] + m['fn']} false claims were caught)")
    add(f"  F1        : {pct(m['f1'])}")
    add("")

    add("CONFUSION MATRIX  (rows = true label, columns = predicted)")
    header = f"  {'':24s}" + "".join(f"{p[:11]:>13s}" for p in PREDICTIONS)
    add(header)
    for t in LABELS:
        counts = "".join(
            f"{sum(1 for r in rows if r['label'] == t and r['predicted'] == p):>13d}"
            for p in PREDICTIONS
        )
        add(f"  {t:24s}{counts}")
    add("")

    add("ACCURACY BY CATEGORY")
    for cat in sorted({r["category"] for r in rows}):
        group = [r for r in rows if r["category"] == cat]
        ok = sum(1 for r in group if r["correct"])
        add(f"  {cat:14s}{ok}/{len(group)} = {pct(safe_div(ok, len(group)))}")
    add("")

    with_topic = [r for r in rows if r["retrieval_hit"] is not None]
    hits = sum(1 for r in with_topic if r["retrieval_hit"])
    add("EVIDENCE RETRIEVAL  (proxy metric)")
    add(f"  Claim topic found in the retrieved evidence: {hits}/{len(with_topic)} "
        f"= {pct(safe_div(hits, len(with_topic)))}")
    add("  (proxy: checks that the topic word appears in a retrieved evidence")
    add("   sentence or title; not human-judged relevance)")
    add("")

    live = [r["latency_s"] for r in rows
            if r["cached_searches"] == 0 and r["predicted"] != "ERROR"]
    add("LATENCY  (per claim, only claims where every search was live)")
    if live:
        add(f"  Average {statistics.mean(live):.1f}s | median "
            f"{statistics.median(live):.1f}s | max {max(live):.1f}s  "
            f"({len(live)} claims)")
    else:
        add("  n/a - all searches came from the cache, so timings would be")
        add("  unrealistically fast. Delete search_cache.json and rerun to measure.")
    add("")

    failures = [r for r in rows if not r["correct"]]
    add(f"FAILURES ({len(failures)})")
    for i, r in enumerate(failures, 1):
        add(f"{i}. {r['claim']}")
        add(f"   true={r['label']}  predicted={r['predicted']}  "
            f"[{r['category']}]  votes for/against = "
            f"{r['votes_for']}/{r['votes_against']}")
        for s in r["sources"]:
            add(f"   - {s['domain']} | {s['status']} | "
                f"nli={s['nli_label']} {s['nli_confidence']} | "
                f"year_conflict={s['year_conflict']} | "
                f"relevant={s.get('relevant', True)} | "
                f"sent_sim={s.get('sentence_similarity', '-')}")
            add(f"       {s['evidence_sentence'][:140]}")
        add("")

    return "\n".join(lines)


# ============================================================
# SAVE
# ============================================================

def save_results(rows):

    with open(RESULTS_FILE, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["claim", "category", "label", "predicted", "correct",
                    "latency_s", "live_searches", "cached_searches",
                    "retrieval_hit", "votes_for", "votes_against", "sources"])
        for r in rows:
            w.writerow([
                r["claim"], r["category"], r["label"], r["predicted"],
                r["correct"], r["latency_s"], r["live_searches"],
                r["cached_searches"], r["retrieval_hit"], r["votes_for"],
                r["votes_against"],
                " ".join(s["domain"] for s in r["sources"]),
            ])


# ============================================================
# MAIN
# ============================================================

def main():

    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None,
                        help="only run this many claims (spread across the file)")
    args = parser.parse_args()

    items = load_claims(args.limit)

    print(f"Running {len(items)} claims...\n")

    rows = []

    for i, item in enumerate(items, 1):

        row = run_one(item)
        rows.append(row)

        mark = "OK " if row["correct"] else "BAD"

        safe_print(
            f"[{i:>2}/{len(items)}] {mark} true={row['label']:<22s} "
            f"pred={row['predicted']:<22s} {row['latency_s']:>5.1f}s  "
            f"{item['claim'][:50]}"
        )

    save_results(rows)

    report = build_report(rows)

    with open(REPORT_FILE, "w", encoding="utf-8") as f:
        f.write(report)

    print("\n")
    safe_print(report)

    print("\nSaved: eval_report.txt and eval_results.csv (backend folder)")


if __name__ == "__main__":
    main()
