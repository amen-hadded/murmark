"""Méthode d'ORIGINE (DCT et DWT+DCT, code du rapport) sur les mêmes 5 extraits de dev et les
mêmes 20 attaques que eval/fec_dev.py --set release, avec la même mesure perceptive.

Le signal tatoué d'origine est reconstruit à l'identique avec la force retenue par sa boucle
adaptative (la boucle est déterministe), relevée par eval/dev_original_quality.py, puis attaqué ;
extraction et critère de succès d'origine (texte identique après strip).

Usage : python eval/original_release_dev.py results/run_NNN_dev_original_quality/dev_original.json [--workers 5]
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")))
from eval.common import dev_files, new_run_dir, provenance, to_jsonable  # noqa: E402
from eval.tune_dev import attacks, load_excerpt  # noqa: E402

NOISE = ((15, 8), (12, 9), (10, 10), (8, 11), (6, 12))


def job(fn, forces):
    from murmark import attacks_ext as A
    from murmark.metrics import nmr_proxy
    from murmark.original_adapter import WATERMARK_TEXT, extended_attack, make_context
    with open(forces, encoding="utf-8") as f:
        prev = json.load(f)
    alpha = {r["cfg"]: r["modulation_strength"] for r in prev if r["file"] == fn}
    x, sr = load_excerpt(fn)
    ctx = make_context()
    w = ctx.watermarker
    text = WATERMARK_TEXT.ljust(80)[:80]
    with contextlib.redirect_stdout(io.StringIO()):
        wm_dct = w.embed_watermark(x, text, w.segment_length, w.seed, alpha["original_DCT"])
        wm_dwt = w.embed_watermark_dwt_dct(x, text, w.segment_length, w.seed, alpha["original_DWT+DCT"],
                                           w.dwt_level, w.dwt_wavelet, w.dwt_coeff_type)
    out = {"file": fn, "alpha": alpha, "quality": {}, "attacks": {}}
    for k, wm in (("dct", wm_dct), ("dwt_dct", wm_dwt)):
        q = nmr_proxy(x, wm, sr)
        out["quality"][k] = {"nmr_tm_total_db": q["nmr_tm_total_db"], "rdf_tm_pct": q["rdf_tm_pct"]}
    std = {k: v for k, v in attacks(sr).items() if not k.startswith("noise_snr")}
    atts = {k: (lambda a, s, f=f: f(a)) for k, f in std.items()}
    for key, wm in (("dct", wm_dct), ("dwt_dct", wm_dwt)):
        rms = float(np.sqrt(np.mean(np.asarray(wm, np.float64) ** 2)))
        hard = {f"bruit SNR {d} dB": (lambda a, s, d=d, sd=sd, rms=rms: (a + np.random.default_rng(sd).normal(0, rms * 10 ** (-d / 20), len(a)), s))
                for d, sd in NOISE}
        hard["MP3 32k"] = A.mp3("32k")
        hard["Opus 24k"] = A.opus("24k")
        hard["AAC 48k"] = A.aac_m4a("48k")
        hard["Rognage 1,37 s + MP3 128k"] = A.chain(A.crop_start(1.37), A.mp3("128k"))
        hard["AAC 128k brut (décalé)"] = A.aac_adts("128k")
        for an, af in {**atts, **hard}.items():
            with contextlib.redirect_stdout(io.StringIO()):
                r = extended_attack(ctx, af, wm, wm, sr)        # la même attaque des deux côtés
            out["attacks"].setdefault(an, {})[key] = bool(r[key]["success"])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("forces", help="fichier dev_original.json écrit par eval/dev_original_quality.py")
    ap.add_argument("--workers", type=int, default=5)
    a = ap.parse_args()
    files = dev_files()
    run = new_run_dir("original_release_dev")
    t0 = time.time()
    with ProcessPoolExecutor(a.workers) as ex:
        res = list(ex.map(job, files, [a.forces] * len(files)))
    ats = list(res[0]["attacks"])
    std, hard = ats[:10], ats[10:]
    L = ["| Méthode d'origine | NMR (dB) | RDF (%) | 10 attaques de réglage | " + " | ".join(hard) + " | Total attaques dures |",
         "|---|---|---|---|" + "---|" * len(hard) + "---|"]
    for k, lab in (("dct", "DCT d'origine"), ("dwt_dct", "DWT+DCT d'origine")):
        nmr = np.mean([r["quality"][k]["nmr_tm_total_db"] for r in res])
        rdf = np.mean([r["quality"][k]["rdf_tm_pct"] for r in res])
        s_std = sum(r["attacks"][at][k] for r in res for at in std)
        s_h = [sum(r["attacks"][at][k] for r in res) for at in hard]
        L.append(f"| {lab} | {nmr:.1f} | {rdf:.1f} | {s_std}/{10 * len(res)} | " + " | ".join(f"{v}/{len(res)}" for v in s_h)
                 + f" | **{sum(s_h)}/{len(hard) * len(res)}** |")
    with open(os.path.join(run, "original_release_dev.json"), "w", encoding="utf-8") as f:
        json.dump(to_jsonable({"provenance": provenance(), "results": res, "wall_min": (time.time() - t0) / 60}),
                  f, indent=1, ensure_ascii=False)
    with open(os.path.join(run, "original_release_dev.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    print("\n".join(L))
    print("->", run)


if __name__ == "__main__":
    main()
