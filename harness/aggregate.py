#!/usr/bin/env python3
"""Combine the four API results into SCORE = min(API 34, 35, 36, 37)."""
import argparse
import datetime
import json
import os
import statistics
import sys

APIS = [34, 35, 36, 37]


def load_results(dirpath):
    out = {}
    for api in APIS:
        path = os.path.join(dirpath, f"result-{api}.json")
        if os.path.exists(path):
            try:
                with open(path) as f:
                    out[api] = json.load(f)
            except Exception as exc:  # noqa: BLE001
                print(f"could not read {path}: {exc}")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="harness/out")
    ap.add_argument("--baseline", default="CURRENT")
    ap.add_argument("--label", default="experiment")
    ap.add_argument("--hypothesis", default="")
    ap.add_argument("--commit", default="")
    ap.add_argument("--status", default="MEASURED")
    ap.add_argument("--tsv", default="")
    args = ap.parse_args()

    os.makedirs(args.dir, exist_ok=True)
    res = load_results(args.dir)
    missing = [a for a in APIS if a not in res]

    lines = [
        f"Run: label={args.label} baseline={args.baseline} commit={args.commit[:12]} hypothesis={args.hypothesis}",
        "",
        "API  version  continuity  recovery  detection  honesty  cost   wakes/day  gates  gates_pass",
    ]
    for api in APIS:
        r = res.get(api)
        if not r:
            lines.append(f"{api:<4} MISSING")
            continue
        gates = r.get("hard_gates", {})
        h = gates.get("honesty")
        c = gates.get("cost")
        g = ("H" if h else "-") + ("C" if c else "-")
        wd = r.get("wakes_per_day")
        lines.append(
            f"{api:<4} {r.get('version_score', 0):7.2f}  {r.get('continuity_score', 0):10.2f}  "
            f"{r.get('recovery_score', 0):8.2f}  {r.get('detection_score', 0):9.2f}  "
            f"{r.get('honesty_score', 0):7.2f}  {r.get('cost_score', 0):5.2f}  "
            f"{(f'{wd:.1f}' if wd is not None else 'n/a'):>9}  {g:<5}  {'PASS' if (h and c) else 'FAIL'}"
        )

    summary = {
        "label": args.label,
        "baseline": args.baseline,
        "hypothesis": args.hypothesis,
        "commit": args.commit,
        "api_scores": {str(a): res[a].get("version_score") for a in res},
        "missing_apis": missing,
    }

    score = None
    avg = None
    if not missing:
        scores = [res[a]["version_score"] for a in APIS]
        score = min(scores)
        avg = statistics.fmean(scores)
        lines.append("")
        lines.append(f"SCORE = {score:.2f}  (min across APIs; average = {avg:.2f})")
        summary["score"] = round(score, 2)
        summary["average"] = round(avg, 2)
    else:
        lines.append("")
        lines.append(f"INCOMPLETE: missing results for APIs {missing}")
        summary["score"] = None
        summary["missing_apis"] = missing

    text = "\n".join(lines)
    print(text)
    with open(os.path.join(args.dir, "summary.txt"), "w") as f:
        f.write(text + "\n")
    with open(os.path.join(args.dir, "aggregate.json"), "w") as f:
        json.dump(summary, f, indent=2)

    if args.tsv and not missing:
        vals = {a: res[a] for a in APIS}

        def mean(key):
            return statistics.fmean(vals[a][key] for a in APIS)

        gates_ok = all(
            vals[a].get("hard_gates", {}).get("honesty") and vals[a].get("hard_gates", {}).get("cost")
            for a in APIS
        )
        row = [
            datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            args.commit[:12],
            args.label,
            args.baseline,
            args.hypothesis.replace("\t", " ").replace("\n", " "),
            f"{score:.2f}",
            *(f"{vals[a]['version_score']:.2f}" for a in APIS),
            f"{mean('continuity_score'):.2f}",
            f"{mean('recovery_score'):.2f}",
            f"{mean('detection_score'):.2f}",
            f"{mean('honesty_score'):.2f}",
            f"{mean('cost_score'):.2f}",
            "PASS" if gates_ok else "FAIL",
            args.status,
        ]
        with open(args.tsv, "w") as f:
            f.write("\t".join(row) + "\n")

    # Always exit 0 so the summary artifact is still uploaded. Missing APIs are reported in summary.txt.
    sys.exit(0)


if __name__ == "__main__":
    main()
