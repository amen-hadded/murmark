"""Résumé de la reproduction (code original, corpus original) et comparaison aux chiffres
publiés dans le rapport (Tableaux 4.1 et 4.2, Fig. 4.6 et 4.8).

Usage : python eval/summarize_baseline.py results/run_003_baseline_report_protocol
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np

PUBLISHED = {
    "quality": {  # Tableau 4.1 (moyennes)
        "snr": {"dct": 43.38, "dwt_dct": 41.09},
        "psnr": {"dct": 63.92, "dwt_dct": 61.63},
        "mse": {"dct": 0.000001, "dwt_dct": 0.000004},
        "ncc": {"dct": 1.00, "dwt_dct": 1.00},
    },
    "robustness": {  # Tableau 4.2 (réussites / 200)
        "aac": {"dct": 70, "dwt_dct": 73},
        "highpass": {"dct": 198, "dwt_dct": 194},
        "mp3": {"dct": 179, "dwt_dct": 163},
        "noise": {"dct": 182, "dwt_dct": 157},
        "resample": {"dct": 2, "dwt_dct": 131},
    },
    "fig46_quality_share": {"dct": 70.9, "dwt_dct": 29.1},
    "fig48_robustness_share": {"dct": 49.1, "dwt_dct": 32.5, "equal": 18.4},
}


def load(run):
    rows = [json.loads(l) for l in open(os.path.join(run, "per_file.jsonl"), encoding="utf-8")]
    return rows


def fnum(v):
    return float(v) if not isinstance(v, str) else float("inf")


def favorable_shares(results):
    """Recalcul EXACT de generate_comparison_graph() de rapport6.py."""
    q = {"dct": 0, "dwt_dct": 0, "total": 0}
    r = {"dct": 0, "dwt_dct": 0, "total": 0}
    for res in results:
        for metric in ("snr", "psnr", "mse", "ncc"):
            q["total"] += 1
            a, b = fnum(res["quality_metrics"][metric]["dct"]), fnum(res["quality_metrics"][metric]["dwt_dct"])
            if metric == "mse":
                if a < b: q["dct"] += 1
                elif b < a: q["dwt_dct"] += 1
            else:
                if a > b: q["dct"] += 1
                elif b > a: q["dwt_dct"] += 1
        for at, ar in res["robustness_results"].items():
            if at not in PUBLISHED["robustness"]:
                continue
            r["total"] += 1
            ds, ws = ar["dct"]["success"], ar["dwt_dct"]["success"]
            if ds and not ws: r["dct"] += 1
            elif ws and not ds: r["dwt_dct"] += 1
            elif ds and ws:
                a, b = fnum(ar["dct"]["quality_metrics"]["snr"]), fnum(ar["dwt_dct"]["quality_metrics"]["snr"])
                if a > b: r["dct"] += 1
                elif b > a: r["dwt_dct"] += 1
    pct = lambda d: {k: 100.0 * d[k] / d["total"] for k in ("dct", "dwt_dct")} | {"equal": 100.0 * (d["total"] - d["dct"] - d["dwt_dct"]) / d["total"]}
    return pct(q), pct(r)


def main(run):
    rows = load(run)
    ok = [r for r in rows if r["ok"]]
    bad = [r for r in rows if not r["ok"]]
    results = [r["result"] for r in ok]
    n = len(results)
    out = {"run": run, "n_files": len(rows), "n_processed": n, "errors": [(r["file"], r["error"]) for r in bad]}
    # qualité
    qual = {}
    for m in ("snr", "psnr", "mse", "ncc"):
        for k in ("dct", "dwt_dct"):
            vals = np.array([fnum(res["quality_metrics"][m][k]) for res in results])
            qual.setdefault(m, {})[k] = {"mean": float(np.mean(vals)), "median": float(np.median(vals)),
                                         "min": float(np.min(vals)), "max": float(np.max(vals))}
    out["quality"] = qual
    # robustesse
    rob = {}
    for at in PUBLISHED["robustness"]:
        for k in ("dct", "dwt_dct"):
            s = sum(bool(res["robustness_results"][at][k]["success"]) for res in results)
            rob.setdefault(at, {})[k] = s
    out["robustness_success_counts"] = rob
    # attaques étendues éventuelles
    ext = sorted({a for res in results for a in res["robustness_results"]} - set(PUBLISHED["robustness"]))
    out["extended_success_counts"] = {a: {k: sum(bool(res["robustness_results"][a][k]["success"]) for res in results)
                                          for k in ("dct", "dwt_dct")} for a in ext}
    # forces de modulation retenues par la boucle adaptative
    for k in ("dct", "dwt_dct"):
        ms = np.array([res[k]["modulation_strength"] for res in results])
        vals, counts = np.unique(np.round(ms, 4), return_counts=True)
        out.setdefault("modulation_strength", {})[k] = {"mean": float(ms.mean()), "max": float(ms.max()),
                                                        "distribution": {str(v): int(c) for v, c in zip(vals, counts)}}
    qs, rs = favorable_shares(results)
    out["fig46_quality_share_pct"] = qs
    out["fig48_robustness_share_pct"] = rs
    # par type de contenu
    speech = [res for res in results if "partie_" in res["file_info"]["path"]]
    music = [res for res in results if "partie_" not in res["file_info"]["path"]]
    out["by_content"] = {}
    for name, grp in (("parole", speech), ("musique", music)):
        out["by_content"][name] = {"n": len(grp),
                                   "snr_dct_mean": float(np.mean([fnum(r["quality_metrics"]["snr"]["dct"]) for r in grp])) if grp else None,
                                   **{f"{at}_{k}": sum(bool(r["robustness_results"][at][k]["success"]) for r in grp)
                                      for at in PUBLISHED["robustness"] for k in ("dct", "dwt_dct")}}
    with open(os.path.join(run, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)

    # tableau texte
    print(f"Fichiers : {len(rows)} ; traités : {n} ; erreurs : {len(bad)} {out['errors'][:3]}")
    print("\nQUALITÉ (moyenne)      reproduit DCT  publié DCT | reproduit DWT+DCT  publié DWT+DCT")
    for m in ("snr", "psnr", "mse", "ncc"):
        print(f"  {m:6s} {qual[m]['dct']['mean']:>14.6g} {PUBLISHED['quality'][m]['dct']:>11g} | "
              f"{qual[m]['dwt_dct']['mean']:>17.6g} {PUBLISHED['quality'][m]['dwt_dct']:>15g}")
    print("\nROBUSTESSE (réussites)  reproduit DCT  publié DCT | reproduit DWT+DCT  publié DWT+DCT")
    for at, v in rob.items():
        print(f"  {at:9s} {v['dct']:>6d}/{n} {PUBLISHED['robustness'][at]['dct']:>8d}/200 | "
              f"{v['dwt_dct']:>10d}/{n} {PUBLISHED['robustness'][at]['dwt_dct']:>11d}/200")
    print("\nFig 4.6 (qualité) :", {k: round(v, 1) for k, v in qs.items()}, " publié", PUBLISHED["fig46_quality_share"])
    print("Fig 4.8 (robustesse) :", {k: round(v, 1) for k, v in rs.items()}, " publié", PUBLISHED["fig48_robustness_share"])
    print("\nForces de modulation :", json.dumps(out["modulation_strength"], ensure_ascii=False))
    print("Par contenu :", json.dumps(out["by_content"], ensure_ascii=False))
    if ext:
        print("Attaques étendues :", out["extended_success_counts"])


if __name__ == "__main__":
    main(sys.argv[1])
