"""Mesure (fichiers de développement HORS corpus) de la fidélité des coefficients MDCT par
bande de fréquence après chaque attaque : SNR_coef(f) = 10 log10( sum C^2 / sum (C - C_att)^2 ).

Sert à CHOISIR la bande d'insertion de la méthode optimisée sur des preuves, sans toucher
au corpus de test. Sortie : results/run_NNN_band_fidelity/fidelity.json + .png

Usage : python eval/measure_band_fidelity.py
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")))
from eval.common import DEV_DIR, dev_files, new_run_dir  # noqa: E402
from murmark.mdct import analyze  # noqa: E402
from murmark import attacks_ext as A  # noqa: E402
from murmark.original_adapter import load_original  # noqa: E402

SR = 44100
M = 1024


def load_dev(path, seconds=60):
    import librosa
    y, sr = librosa.load(path, sr=None, mono=True)
    if sr != SR:
        y = librosa.resample(y, orig_sr=sr, target_sr=SR)
    n = len(y)
    start = min(int(20 * SR), max(0, n - seconds * SR))  # éviter l'intro
    return y[start: start + seconds * SR].astype(np.float32)


def main():
    orig = load_original()
    att = orig.AudioAttacker()
    attacks = {
        "mp3_128k (rapport)": lambda x, sr: (att.mp3_compression(x, sr, "128k"), sr),
        "aac_128k (rapport)": lambda x, sr: (att.aac_compression(x, sr, "128k"), sr),
        "highpass_500 (rapport)": lambda x, sr: (att.highpass_filter(x, sr, 500), sr),
        "resample_sr/2 (rapport)": lambda x, sr: (att.resample(x, sr, sr // 2), sr),
        "noise_0.005 (rapport)": lambda x, sr: (x + np.random.default_rng(1).normal(0, 0.005, len(x)), sr),
        "mp3_64k": A.mp3("64k"),
        "aac_m4a_64k": A.aac_m4a("64k"),
        "opus_64k": A.opus("64k"),
    }
    files = dev_files()
    edges = np.arange(0, 16001, 250)
    freqs = (np.arange(M) + 0.5) * SR / (2 * M)
    out = {"edges_hz": edges.tolist(), "per_file": {}, "notes": "SNR coefficient MDCT (M=1024, 44.1 kHz), grille alignée"}
    agg = {k: [np.zeros(len(edges) - 1), np.zeros(len(edges) - 1)] for k in attacks}
    for fn in files:
        x = load_dev(os.path.join(DEV_DIR, fn))
        C, n = analyze(x, M)
        res = {}
        for name, f in attacks.items():
            y, sr2 = f(x.copy(), SR)
            y = np.asarray(y, dtype=np.float64)
            if len(y) < n:
                y = np.concatenate([y, np.zeros(n - len(y))])
            y = y[:n]
            # contrôle d'alignement (décalage entier estimé par corrélation sur 2 s)
            seg = slice(SR * 5, SR * 7)
            xc = np.correlate(y[SR * 5 - 3000: SR * 7 + 3000], x[seg], "valid")
            lag = int(np.argmax(xc)) - 3000
            Ca, _ = analyze(y, M)
            s_b, e_b = [], []
            for lo, hi in zip(edges[:-1], edges[1:]):
                sel = (freqs >= lo) & (freqs < hi)
                s = np.sum(C[1:-1, sel] ** 2)
                e = np.sum((C[1:-1, sel] - Ca[1:-1, sel]) ** 2)
                s_b.append(s); e_b.append(e)
            s_b, e_b = np.array(s_b), np.array(e_b)
            agg[name][0] += s_b; agg[name][1] += e_b
            res[name] = {"snr_db": (10 * np.log10(s_b / np.maximum(e_b, 1e-30))).round(2).tolist(), "lag": lag}
            print(fn, name, "lag", lag, "SNR 0.5-1k/1-2k/2-4k/4-6k/7-11k:",
                  [round(float(10 * np.log10(s_b[(edges[:-1] >= lo) & (edges[:-1] < hi)].sum() /
                                               e_b[(edges[:-1] >= lo) & (edges[:-1] < hi)].sum())), 1)
                   for lo, hi in ((500, 1000), (1000, 2000), (2000, 4000), (4000, 6000), (7000, 11000))], flush=True)
        out["per_file"][fn] = res
    out["aggregate_snr_db"] = {k: (10 * np.log10(v[0] / np.maximum(v[1], 1e-30))).round(2).tolist() for k, v in agg.items()}
    run = new_run_dir("band_fidelity")
    with open(os.path.join(run, "fidelity.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(10, 5))
    ctr = (edges[:-1] + edges[1:]) / 2
    for k, v in out["aggregate_snr_db"].items():
        ax.plot(ctr, v, label=k)
    ax.axvspan(7277, 14553, color="red", alpha=0.08, label="bande DCT d'origine (33-66 %)")
    ax.set_xlabel("Fréquence (Hz)"); ax.set_ylabel("SNR des coefficients après attaque (dB)")
    ax.set_ylim(-5, 45); ax.grid(alpha=.3); ax.legend(fontsize=8)
    ax.set_title("Fidélité des coefficients MDCT par bande (fichiers de dev, hors corpus)")
    fig.tight_layout(); fig.savefig(os.path.join(run, "fidelity.png"), dpi=130)
    print("->", run)


if __name__ == "__main__":
    main()
