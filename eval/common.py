"""Outils communs aux campagnes d'évaluation : dossiers de sons, sérialisation, provenance.

Les sons ne sont pas fournis avec le projet. Deux dossiers, à la racine ou désignés par une variable d'environnement :
  - dev_audio/ (MURMARK_DEV) : quelques sons de 2 minutes ou plus, pour les réglages ;
  - corpus/ (MURMARK_CORPUS) : les fichiers mp3 de la comparaison (ceux du rapport : 200 fichiers).
"""
from __future__ import annotations

import json
import math
import os
import platform
import subprocess
import sys

import numpy as np

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
CORPUS_DIR = os.environ.get("MURMARK_CORPUS") or os.path.join(ROOT, "corpus")
DEV_DIR = os.environ.get("MURMARK_DEV") or os.path.join(ROOT, "dev_audio")
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _lister(dossier, extensions, variable):
    noms = sorted(f for f in os.listdir(dossier) if f.lower().endswith(extensions)) if os.path.isdir(dossier) else []
    if not noms:
        raise SystemExit(f"Aucun son dans {dossier} : déposez-y des fichiers {', '.join(extensions)}, "
                         f"ou désignez un autre dossier par la variable {variable}.")
    return noms


def dev_files():
    """Noms des sons de développement, dans l'ordre alphabétique."""
    return _lister(DEV_DIR, (".mp3", ".wav"), "MURMARK_DEV")


def corpus_files():
    """Chemins du corpus, sans les fichiers *_watermarked qu'écrit l'outil d'origine."""
    return [os.path.join(CORPUS_DIR, f) for f in _lister(CORPUS_DIR, (".mp3",), "MURMARK_CORPUS") if "_watermarked" not in f]


def to_jsonable(o):
    if isinstance(o, dict):
        return {str(k): to_jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [to_jsonable(v) for v in o]
    if isinstance(o, (np.floating, float)):
        v = float(o)
        if math.isinf(v):
            return "inf" if v > 0 else "-inf"
        if math.isnan(v):
            return "nan"
        return v
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, np.ndarray):
        return to_jsonable(o.tolist())
    return o


def done_files(jsonl_path):
    done = set()
    if os.path.exists(jsonl_path):
        with open(jsonl_path, encoding="utf-8") as f:
            for line in f:
                try:
                    done.add(json.loads(line)["file"])
                except Exception:
                    pass
    return done


def files_to_retry(jsonl_path, needle="MemoryError"):
    """Fichiers dont la DERNIÈRE ligne est un échec dû à l'environnement (ex. mémoire vive saturée),
    à recalculer. L'ancienne ligne est conservée ; à la lecture, la dernière ligne d'un fichier fait
    foi (dict {fichier: ligne} construit dans l'ordre du fichier)."""
    last = {}
    if os.path.exists(jsonl_path):
        with open(jsonl_path, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                last[r["file"]] = r
    return {k for k, r in last.items() if not r.get("ok") and needle in str(r.get("error", ""))}


def append_jsonl(path, record):
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(to_jsonable(record), ensure_ascii=False) + "\n")


def new_run_dir(prefix):
    """Nouveau dossier numéroté, jamais écrasé : results/run_NNN_<prefix>."""
    base = os.path.join(ROOT, "results")
    os.makedirs(base, exist_ok=True)
    nums = [int(d[4:7]) for d in os.listdir(base) if d.startswith("run_") and d[4:7].isdigit()]
    n = (max(nums) + 1) if nums else 1
    path = os.path.join(base, f"run_{n:03d}_{prefix}")
    os.makedirs(path)
    return path


def provenance():
    import scipy, pywt, librosa, pydub  # noqa
    ff = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True).stdout.splitlines()[0]
    return {
        "python": sys.version, "platform": platform.platform(),
        "numpy": np.__version__, "scipy": scipy.__version__, "pywt": pywt.__version__,
        "librosa": librosa.__version__, "ffmpeg": ff,
    }
