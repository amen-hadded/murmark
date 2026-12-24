"""Point de référence sur les fichiers de DÉVELOPPEMENT : la méthode d'ORIGINE (DCT et
DWT+DCT, boucle adaptative d'origine, force initiale 0,01) sur les mêmes extraits de 90 s
que tune_dev.py, avec les mêmes mesures (SNR du rapport, segSNR, NMR proxy) et les mêmes
attaques (succès = texte identique, extraction d'origine).

Usage : python eval/dev_original_quality.py
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")))
from eval.common import dev_files, new_run_dir, to_jsonable  # noqa: E402
from eval.tune_dev import attacks, load_excerpt  # noqa: E402


def job(fn, method):
    from murmark.original_adapter import make_context, WATERMARK_TEXT
    from murmark.metrics import nmr_proxy, segsnr, report_metrics
    x, sr = load_excerpt(fn)
    fmt = "mp3" if fn.endswith(".mp3") else "wav"
    ctx = make_context()
    w = ctx.watermarker
    t0 = time.perf_counter()
    with contextlib.redirect_stdout(io.StringIO()):
        if method == "DCT":
            wm, ms = w.embed_watermark_with_test((x, sr), WATERMARK_TEXT, method="DCT", fmt=fmt)
        else:
            wm, ms = w.embed_watermark_with_test((x, sr), WATERMARK_TEXT, method="DWT+DCT", dwt_level=1,
                                                 dwt_wavelet="haar", dwt_coeff_type="cA", fmt=fmt)
    t_emb = time.perf_counter() - t0
    out = {"cfg": f"original_{method}", "file": fn, "modulation_strength": ms, "embed_s": t_emb,
           **report_metrics(x, wm), "segsnr": segsnr(x, wm), **nmr_proxy(x, wm, sr), "attacks": {}}
    for an, af in attacks(sr).items():
        ya, _ = af(np.copy(wm))
        with contextlib.redirect_stdout(io.StringIO()):
            try:
                if method == "DCT":
                    txt = w.extract_watermark(ya, len(WATERMARK_TEXT), modulation_strength=w.modulation_strength)
                else:
                    txt = w.extract_watermark_dwt_dct(ya, len(WATERMARK_TEXT), modulation_strength=w.modulation_strength,
                                                      dwt_level=1, dwt_wavelet="haar", dwt_coeff_type="cA")
            except Exception:
                txt = ""
        out["attacks"][an] = {"ok": txt.strip() == WATERMARK_TEXT.strip()}
    return out


def main():
    files = dev_files()
    run = new_run_dir("dev_original_quality")
    jobs = [(f, m) for m in ("DCT", "DWT+DCT") for f in files]
    res = []
    with ProcessPoolExecutor(max_workers=4) as ex:
        for r in ex.map(job, *zip(*jobs)):
            res.append(r)
            print(r["cfg"], r["file"], "ms", r["modulation_strength"], "NMR", round(r["nmr_total_db"], 1),
                  "RDF", round(r["rdf_pct"], 1), "SNR", round(r["snr"], 1),
                  {a: int(v["ok"]) for a, v in r["attacks"].items()}, flush=True)
    with open(os.path.join(run, "dev_original.json"), "w", encoding="utf-8") as f:
        json.dump(to_jsonable(res), f, indent=1)
    for m in ("original_DCT", "original_DWT+DCT"):
        rr = [r for r in res if r["cfg"] == m]
        print(f"{m:18s} NMR {np.mean([r['nmr_total_db'] for r in rr]):6.1f} RDF {np.mean([r['rdf_pct'] for r in rr]):5.1f} "
              f"SNR {np.mean([r['snr'] for r in rr]):5.1f} | " +
              " ".join(f"{a}:{sum(r['attacks'][a]['ok'] for r in rr)}/{len(rr)}" for a in rr[0]["attacks"]))
    print("->", run)


if __name__ == "__main__":
    main()
