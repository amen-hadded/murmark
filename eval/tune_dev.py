"""Réglage de la méthode optimisée sur les fichiers de DÉVELOPPEMENT (hors corpus de test).

Pour chaque configuration : qualité (SNR, segSNR, NMR proxy) + robustesse (succès CRC et
taux d'erreur brut des bits codés avant Viterbi) sous les attaques du rapport et des codecs
à bas débit. Un facteur change à la fois par rapport à la configuration de référence.

Usage : python eval/tune_dev.py [configurations séparées par des virgules]
        (TUNE_WORKERS : nombre de processus, 4 par défaut ; compter 1 à 2 Go de mémoire chacun)
"""
from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import numpy as np

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")))
from eval.common import DEV_DIR, dev_files, new_run_dir, to_jsonable  # noqa: E402

SECONDS = 90


def load_excerpt(fn):
    import librosa
    y, sr = librosa.load(os.path.join(DEV_DIR, fn), sr=None, mono=True)
    start = int(20 * sr)
    return y[start: start + SECONDS * sr].astype(np.float32), sr


def attacks(sr):
    from murmark.original_adapter import load_original
    from murmark import attacks_ext as A
    att = load_original().AudioAttacker()
    return {
        "mp3_128k": lambda x: (att.mp3_compression(x, sr, "128k"), sr),
        "aac_128k": lambda x: (att.aac_compression(x, sr, "128k"), sr),
        "highpass_500": lambda x: (att.highpass_filter(x, sr, 500), sr),
        "resample_half": lambda x: (att.resample(x, sr, sr // 2), sr),
        "noise_0.005": lambda x: (x + np.random.default_rng(7).normal(0, 0.005, len(x)), sr),
        "mp3_96k": lambda x: A.mp3("96k")(x, sr),
        "aac_96k": lambda x: A.aac_m4a("96k")(x, sr),
        "mp3_64k": lambda x: A.mp3("64k")(x, sr),
        "aac_64k": lambda x: A.aac_m4a("64k")(x, sr),
        "opus_64k": lambda x: A.opus("64k")(x, sr),
        # bruit RELATIF (cas de la parole enregistrée bas : sigma=0,005 n'y est qu'à 12-14 dB
        # sous le signal) ; la méthode optimisée est invariante au gain, donc équivalent à
        # « signal ramené à bas niveau + bruit 0,005 »
        "noise_snr15": lambda x: (x + np.random.default_rng(8).normal(0, np.sqrt(np.mean(x ** 2)) * 10 ** (-15 / 20), len(x)), sr),
        "noise_snr12": lambda x: (x + np.random.default_rng(9).normal(0, np.sqrt(np.mean(x ** 2)) * 10 ** (-12 / 20), len(x)), sr),
    }


def job(cfg_name, cfg, fn):
    from murmark import improved as I, ecc
    from murmark.mdct import analyze
    from murmark.metrics import nmr_proxy, segsnr, report_metrics
    from murmark.original_adapter import WATERMARK_TEXT
    base = {'v2': I.V2, 'best': I.BEST, 'robust': I.ROBUST, 'best_v1': I.BEST_V1, 'best_conv': I.BEST_CONV,
            'robust_conv': I.ROBUST_CONV}.get(cfg.get('base'), I.V1)
    p = replace(base, **{k: (tuple(v) if isinstance(v, list) else v) for k, v in cfg.items() if k != 'base'})
    x, sr = load_excerpt(fn)
    payload = WATERMARK_TEXT.encode()
    lay = I.Layout(p, len(payload))
    coded = ecc.conv_encode(ecc.bytes_to_bits(ecc.add_crc(payload)))
    t0 = time.perf_counter()
    wm, info = I.embed(x, sr, payload, p)
    t_emb = time.perf_counter() - t0
    q = report_metrics(x, wm)
    nm = nmr_proxy(x, wm, sr)
    out = {"cfg": cfg_name, "file": fn, "snr": q["snr"], "segsnr": segsnr(x, wm), **nm,
           "embed_s": t_emb, "info": info, "attacks": {}}
    for an, af in attacks(sr).items():
        ya, sra = af(np.copy(wm))
        y = I._to_canon(ya, sra)
        C, n = analyze(y, p.M)
        fr = np.arange(1, C.shape[0] - 1)
        ok, msg, inf = I._decode_from_C(C, fr, fr % lay.P, lay, p, return_acc=True)
        raw_ber = float(np.mean((inf["acc"] < 0).astype(np.uint8) != coded))
        out["attacks"][an] = {"ok": bool(ok and msg == payload), "raw_ber": raw_ber,
                              "pilot": inf["pilot_score"], "dd_passes": inf["dd_passes"]}
    return out


CONFIGS = {
    # bases figées sur la configuration en vigueur au moment de chaque campagne :
    # run_012 -> BEST_V1 (beta 0,8, garde 6 dB) ; run_014 -> BEST_CONV / ROBUST_CONV
    "best": {"base": "best_v1"},
    "robust": {"base": "robust_conv"},
    "scs_b3.2_a0.5": {"base": "best_conv", "beta": 3.2},
    "scs_b1.2_a0.67": {"base": "best_v1", "beta": 1.2, "dc_alpha": 0.6667},
    "scs_b1.6_a0.5": {"base": "best_v1", "beta": 1.6, "dc_alpha": 0.5},
    "scs_b2.4_a0.33": {"base": "best_v1", "beta": 2.4, "dc_alpha": 0.3333},
    "L28_b1.13": {"base": "best_v1", "L": 28, "beta": 1.131},
    "L28_scs_b2.26_a0.5": {"base": "best_v1", "L": 28, "beta": 2.263, "dc_alpha": 0.5},
    "v1_b0.8_tg6": {"beta": 0.8, "decay_db": 6.0},
    "v1_b0.9_tg6": {"beta": 0.9, "decay_db": 6.0},
    "v1_b1.0_tg6": {"beta": 1.0, "decay_db": 6.0},
    "v1_b0.9_tg4": {"beta": 0.9, "decay_db": 4.0},
    "v2_b1.1_tg6": {"base": "v2", "beta": 1.1, "decay_db": 6.0, "transient_db": 0.0},
    "v2": {"base": "v2"},
    "v2_beta0.7": {"base": "v2", "beta": 0.7},
    "v2_beta1.1": {"base": "v2", "beta": 1.1},
    "v2_L14_b0.64": {"base": "v2", "L": 14, "beta": 0.64},
    "v2_L42_b1.1": {"base": "v2", "L": 42, "beta": 1.1},
    "v2_fhi3000": {"base": "v2", "f_hi": 3000.0},
    "v2_noguard": {"base": "v2", "transient_db": 0.0},
    "v2_nowhiten": {"base": "v2", "whiten": False, "embed_iters": 1},
    "ref": {},
    "no_dd_weighting": {"dd_iters": 0},
    "beta_0.4": {"beta": 0.4},
    "beta_0.8": {"beta": 0.8},
    "beta_1.0": {"beta": 1.0},
    "L_7": {"L": 7},
    "L_21_1sync": {"L": 21, "sync_hz": (1200.0,)},
    "dc_0.7": {"dc_alpha": 0.7},
    "band_600_3000": {"f_hi": 3000.0},
    "band_600_5500": {"f_hi": 5500.0},
}


def main():
    names = sys.argv[1].split(",") if len(sys.argv) > 1 else list(CONFIGS)
    files = dev_files()
    run = new_run_dir("tune_dev")
    jobs = [(n, CONFIGS[n], f) for n in names for f in files]
    res = []
    partial = os.path.join(run, "tune_partial.jsonl")   # écrit au fil de l'eau (reprise après arrêt)
    with ProcessPoolExecutor(max_workers=int(os.environ.get("TUNE_WORKERS", "4"))) as ex:
        for r in ex.map(job, *zip(*jobs)):
            res.append(r)
            with open(partial, "a", encoding="utf-8") as f:
                f.write(json.dumps(to_jsonable(r)) + "\n")
            print(r["cfg"], r["file"], "NMR", round(r["nmr_total_db"], 1), "RDF", round(r["rdf_pct"], 1),
                  "SNR", round(r["snr"], 1), {a: (int(v["ok"]), round(v["raw_ber"], 3)) for a, v in r["attacks"].items()}, flush=True)
    with open(os.path.join(run, "tune.json"), "w", encoding="utf-8") as f:
        json.dump(to_jsonable({"configs": CONFIGS, "results": res}), f, indent=1)
    # résumé
    print("\n=== résumé (moyennes sur", len(files), "fichiers) ===")
    an = list(res[0]["attacks"])
    print(f"{'config':18s} {'NMR':>6s} {'RDF%':>5s} {'SNR':>5s} | " + " ".join(f"{a[:8]:>8s}" for a in an))
    for n in names:
        rr = [r for r in res if r["cfg"] == n]
        line = f"{n:18s} {np.mean([r['nmr_total_db'] for r in rr]):6.1f} {np.mean([r['rdf_pct'] for r in rr]):5.1f} {np.mean([r['snr'] for r in rr]):5.1f} | "
        line += " ".join(f"{sum(r['attacks'][a]['ok'] for r in rr)}/{len(rr)} {np.mean([r['attacks'][a]['raw_ber'] for r in rr]):.2f}".rjust(8)[:8] for a in an)
        print(line)
    print("->", run)


if __name__ == "__main__":
    main()
