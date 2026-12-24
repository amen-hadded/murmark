"""Code correcteur et taille du message : comparaison sur les fichiers de dev (hors corpus).

Variantes : code {convolutif K=7 R=1/3, turbo R=1/3, turbo R=1/5} x message {80 octets bruts,
48 octets compacts sans perte}. L'insertion est IDENTIQUE (configuration BEST : même pas,
même compensation, même garde temporelle) : seule la suite de bits insérée change, donc la
distorsion aussi est la même (contrôlé ici par le NMR de chaque variante).

Attaques : les 10 attaques de réglage (eval/tune_dev.py) + bruit blanc à SNR fixé (15, 12, 10,
8, 6 dB) + MP3 32k, Opus 24k, AAC 48k. Extraction sans recherche de synchronisation (aucune
de ces attaques ne décale le signal), même règle pour toutes les variantes.

Usage : python eval/fec_dev.py [--workers 5] [--set final | release]
  --set final   : variantes de la configuration finale (pilotes, passes de pondération) ;
  --set release : configuration livrée, avec recherche de synchronisation et deux attaques qui décalent le son.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import numpy as np

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")))
from eval.common import dev_files, new_run_dir, provenance, to_jsonable  # noqa: E402
from eval.tune_dev import attacks, load_excerpt  # noqa: E402
from murmark.original_adapter import WATERMARK_TEXT as TEXT  # noqa: E402

FECS = ("conv", "turbo3", "turbo5")
NOISE = ((15, 8), (12, 9), (10, 10), (8, 11), (6, 12))


SET = os.environ.get("FEC_DEV_SET", "fec")


def variants():
    from murmark import payload as P
    raw = (TEXT.encode(), lambda m: m.decode("utf-8", "replace"))
    cmp_ = (P.pack(TEXT), lambda m: P.unpack(m) or "")
    if SET == "final":
        return {"conv|80o (BEST précédent)": ({"fec": "conv"}, *raw),
                "turbo5|80o|pilotes": ({"fec": "turbo5", "pilot_init": True}, *raw),
                "turbo5|48o|pilotes": ({"fec": "turbo5", "pilot_init": True}, *cmp_),
                "turbo5|48o|pilotes|dd4": ({"fec": "turbo5", "pilot_init": True, "dd_iters": 4}, *cmp_)}
    if SET == "release":     # configuration livrée (I.BEST), conditions réelles : recherche de synchro
        return {"BEST précédent (conv, 80 o)": ("BEST_CONV", *raw),
                "BEST final, texte 80 o": ("BEST", *raw),
                "BEST final, compact 48 o": ("BEST", *cmp_)}
    return {f"{fec}|{name}": ({"fec": fec}, data, dec)
            for fec in FECS
            for name, data, dec in (("80o", *raw), ("48o", *cmp_))}


def job(fn):
    from murmark import improved as I, attacks_ext as A
    from murmark.metrics import nmr_proxy
    x, sr = load_excerpt(fn)
    std = attacks(sr)
    std = {k: v for k, v in std.items() if not k.startswith("noise_snr")}
    out = {"file": fn, "rows": {}}
    for vn, (kw, payload, dec) in variants().items():
        p = getattr(I, kw) if isinstance(kw, str) else replace(I.BEST_CONV, **kw)
        t0 = time.perf_counter()
        wm, info = I.embed(x, sr, payload, p)
        t_emb = time.perf_counter() - t0
        q = nmr_proxy(x, wm, sr)
        target = dec(payload)
        rms = float(np.sqrt(np.mean(np.asarray(wm, np.float64) ** 2)))
        atts = dict(std)
        for d, s in NOISE:
            atts[f"bruit SNR {d} dB"] = (lambda y, d=d, s=s: (y + np.random.default_rng(s).normal(0, rms * 10 ** (-d / 20), len(y)), sr))
        atts["MP3 32k"] = lambda y: A.mp3("32k")(y, sr)
        atts["Opus 24k"] = lambda y: A.opus("24k")(y, sr)
        atts["AAC 48k"] = lambda y: A.aac_m4a("48k")(y, sr)
        if SET == "release":
            rogner = A.chain(A.crop_start(1.37), A.mp3("128k"))
            atts["Rognage 1,37 s + MP3 128k"] = lambda y: rogner(y, sr)
            atts["AAC 128k brut (décalé)"] = lambda y: A.aac_adts("128k")(y, sr)
        r = {"nmr_tm_total_db": q["nmr_tm_total_db"], "rdf_tm_pct": q["rdf_tm_pct"], "embed_s": t_emb,
             "repetitions": info["repetitions"], "attacks": {}}
        for an, af in atts.items():
            ya, sra = af(np.copy(wm).astype(np.float64))
            t1 = time.perf_counter()
            ok, msg, inf = I.extract(ya, sra, len(payload), p, search=(SET == "release"))
            r["attacks"][an] = {"success": bool(ok and dec(msg) == target), "extract_s": time.perf_counter() - t1,
                                "pilot": inf.get("pilot_score"), "dd_passes": inf.get("dd_passes")}
        out["rows"][vn] = r
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument("--set", default="fec", choices=["fec", "final", "release"])
    a = ap.parse_args()
    os.environ["FEC_DEV_SET"] = a.set          # transmis aux processus de calcul (lancés après)
    global SET
    SET = a.set
    files = dev_files()
    run = new_run_dir({"fec": "fec_dev", "final": "final_dev", "release": "release_dev"}[a.set])
    t0 = time.time()
    with ProcessPoolExecutor(a.workers) as ex:
        res = list(ex.map(job, files))
    vnames = list(variants())
    ats = list(res[0]["rows"][vnames[0]]["attacks"])
    std = ats[:10]
    hard = ats[10:]
    L = ["| Variante | NMR (dB) | RDF (%) | 10 attaques de réglage | " + " | ".join(hard) + " | Total attaques dures | Extraction moy. (s) |",
         "|---|---|---|---|" + "---|" * len(hard) + "---|---|"]
    for vn in vnames:
        rows = [r["rows"][vn] for r in res]
        nmr = np.mean([r["nmr_tm_total_db"] for r in rows])
        rdf = np.mean([r["rdf_tm_pct"] for r in rows])
        s_std = sum(r["attacks"][a]["success"] for r in rows for a in std)
        s_hard = [sum(r["attacks"][a]["success"] for r in rows) for a in hard]
        tx = np.mean([r["attacks"][a]["extract_s"] for r in rows for a in ats])
        L.append(f"| {vn} | {nmr:.1f} | {rdf:.1f} | {s_std}/{10 * len(rows)} | " + " | ".join(f"{v}/{len(rows)}" for v in s_hard)
                 + f" | **{sum(s_hard)}/{len(hard) * len(rows)}** | {tx:.2f} |")
    with open(os.path.join(run, "fec_dev.json"), "w", encoding="utf-8") as f:
        json.dump(to_jsonable({"provenance": provenance(), "files": files, "results": res,
                               "wall_min": (time.time() - t0) / 60}), f, indent=1, ensure_ascii=False)
    with open(os.path.join(run, "fec_dev.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    print("\n".join(L))
    print("->", run)


if __name__ == "__main__":
    main()
