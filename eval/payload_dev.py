"""Effet de la TAILLE de la charge utile sur la robustesse (fichiers de dev, hors corpus).

Trois charges, même configuration BEST, mêmes extraits, mêmes attaques :
  - 80 octets : texte brut du rapport (protocole d'origine) ;
  - 48 octets : le MÊME message codé sans perte (murmark/payload.py) ;
  - 16 octets : identifiant court (il faudrait un registre, ex. la blockchain, pour retrouver
    le message complet : ce n'est plus le même service).
Attaques plus dures que celles du rapport, pour séparer les variantes : bruit blanc à SNR
fixé par rapport au signal marqué, MP3 32k, Opus 24k, AAC 48k.

Usage : python eval/payload_dev.py [--workers 5]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")))
from eval.common import dev_files, new_run_dir, provenance, to_jsonable  # noqa: E402
from eval.tune_dev import load_excerpt  # noqa: E402
from murmark.original_adapter import WATERMARK_TEXT as TEXT  # noqa: E402

NOISE = ((15, 8), (12, 9), (10, 10), (8, 11), (6, 12))
ATTACKS = [f"bruit SNR {d} dB" for d, _ in NOISE] + ["MP3 32k", "Opus 24k", "AAC 48k"]


def payloads():
    from murmark import payload as P
    return {"80 octets (texte brut du rapport)": (TEXT.encode(), lambda m: m.decode("utf-8", "replace")),
            "48 octets (même message, codage sans perte)": (P.pack(TEXT), lambda m: P.unpack(m) or ""),
            "16 octets (identifiant court)": (bytes.fromhex(TEXT[-40:-8]), lambda m: m.hex())}


def job(fn):
    from murmark import improved as I, attacks_ext as A
    x, sr = load_excerpt(fn)
    out = {"file": fn, "rows": {}}
    for pn, (payload, dec) in payloads().items():
        wm, info = I.embed(x, sr, payload, I.BEST)
        target = dec(payload)
        rms = float(np.sqrt(np.mean(np.asarray(wm, np.float64) ** 2)))
        atts = {f"bruit SNR {d} dB": (lambda y, d=d, s=s: (y + np.random.default_rng(s).normal(0, rms * 10 ** (-d / 20), len(y)), sr))
                for d, s in NOISE}
        atts["MP3 32k"] = lambda y: A.mp3("32k")(y, sr)
        atts["Opus 24k"] = lambda y: A.opus("24k")(y, sr)
        atts["AAC 48k"] = lambda y: A.aac_m4a("48k")(y, sr)
        r = {"repetitions": info["repetitions"]}
        for an, af in atts.items():
            ya, sra = af(np.copy(wm).astype(np.float64))
            ok, msg, inf = I.extract(ya, sra, len(payload), I.BEST, search=False)
            r[an] = {"success": bool(ok and dec(msg) == target), "pilot": inf.get("pilot_score"),
                     "soft_corr": inf.get("soft_corr")}
        out["rows"][pn] = r
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=5)
    a = ap.parse_args()
    files = dev_files()
    run = new_run_dir("payload_dev")
    t0 = time.time()
    with ProcessPoolExecutor(a.workers) as ex:
        res = list(ex.map(job, files))
    names = list(payloads())
    L = ["| Charge utile | Répétitions en 90 s | " + " | ".join(ATTACKS) + " |", "|---|---|" + "---|" * len(ATTACKS)]
    for pn in names:
        rep = np.mean([r["rows"][pn]["repetitions"] for r in res])
        L.append(f"| {pn} | {rep:.1f} | " + " | ".join(f"{sum(r['rows'][pn][at]['success'] for r in res)}/{len(res)}" for at in ATTACKS) + " |")
    with open(os.path.join(run, "payload_dev.json"), "w", encoding="utf-8") as f:
        json.dump(to_jsonable({"provenance": provenance(), "files": files, "results": res,
                               "wall_min": (time.time() - t0) / 60}), f, indent=1, ensure_ascii=False)
    with open(os.path.join(run, "payload_dev.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    print("\n".join(L))
    print("->", run)


if __name__ == "__main__":
    main()
