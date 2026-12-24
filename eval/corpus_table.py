"""Tableaux du corpus à partir de results/corpus.csv : une ligne par fichier et par version, 1 si le message est relu.

  murmark           version actuelle (25 fichiers tirés au hasard)
  murmark_previous  version précédente : même insertion, code correcteur et message moins efficaces
  dct, dwt_dct      code d'origine du rapport

Chaque tableau ne compte que les fichiers traités par toutes les versions comparées.

Usage : python eval/corpus_table.py [results/corpus.csv]
"""
from __future__ import annotations

import csv
import os
import sys

NOMS = {"murmark": "Murmark", "murmark_previous": "Murmark, previous version", "dct": "DCT", "dwt_dct": "DWT+DCT"}
ATTAQUES = {"none": "None", "mp3_128k": "MP3 128 kb/s", "aac_128k": "AAC 128 kb/s", "highpass_500hz": "High-pass filter, 500 Hz",
            "resample_half": "Resampling to half the rate", "noise_0.005": "Noise, sigma 0.005", "mp3_64k": "MP3 64 kb/s", "aac_64k": "AAC 64 kb/s",
            "aac_128k_raw": "Raw AAC 128 kb/s (shifts the sound)", "opus_64k": "Opus 64 kb/s", "lowpass_4khz": "Low-pass filter, 4 kHz",
            "bandpass_500_4000hz": "Band-pass filter, 500 to 4000 Hz", "gain_0.5": "Volume halved", "cut_1.5s": "First 1.5 s cut off",
            "resample_48khz": "Conversion to 48 kHz", "mp3_128k_noise_gain": "MP3 128 kb/s, then noise and volume"}


def lire(chemin):
    d = {}
    with open(chemin, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            d.setdefault(r["version"], {})[int(r["file"])] = r
    return d


def tableau(d, versions):
    communs = sorted(set.intersection(*(set(d[v]) for v in versions)))
    moyenne = lambda v, c: sum(float(d[v][n][c]) for n in communs) / len(communs)
    l = ["| Change | " + " | ".join(NOMS[v] for v in versions) + " |", "|---|" + "---|" * len(versions)]
    for a, nom in ATTAQUES.items():
        cases = [None if d[v][communs[0]][a] == "" else sum(int(d[v][n][a]) for n in communs) for v in versions]
        l.append(f"| {nom} | " + " | ".join("not measured" if c is None else str(c) for c in cases) + " |")
    for c, nom, f in (("snr_db", "Mean SNR (dB)", "{:.1f}"), ("nmr_db", "Mean noise-to-mask ratio (dB)", "{:.1f}"),
                      ("frames_above_threshold_pct", "Frames above the masking threshold (%)", "{:.1f}")):
        l.append(f"| {nom} | " + " | ".join(f.format(moyenne(v, c)) for v in versions) + " |")
    return len(communs), "\n".join(l)


def main(chemin):
    d = lire(chemin)
    for versions in (("murmark_previous", "dct", "dwt_dct"), ("murmark", "murmark_previous", "dct", "dwt_dct")):
        if all(v in d for v in versions):
            n, t = tableau(d, versions)
            print(f"Messages read, out of {n} files:\n\n{t}\n")
    for v in ("murmark", "murmark_previous"):
        if v in d:
            print(f"False detections in unmarked files, {NOMS[v]}: {sum(int(r['false_detection']) for r in d[v].values())} out of {len(d[v])}")


if __name__ == "__main__":
    racine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(racine, "results", "corpus.csv"))
