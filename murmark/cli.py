"""Ligne de commande de Murmark (méthode : improved.py, configuration BEST).

  python -m murmark embed   entree.mp3 sortie.wav --text "A:...|D:...|H:..." [--key CLE]
  python -m murmark extract fichier.mp3 [--key CLE]

Les mêmes commandes existent en français (inserer, extraire, --texte, --cle, --profil) et répondent en français.

Profil (--profile) : « standard » (I.BEST, défaut à l'insertion) ou « robust » (I.ROBUST : +3 dB de distorsion,
plus résistant au bruit fort ; non validé avec le turbo-code). À la lecture, « auto » (défaut) essaie les deux.

Format du message (--format, défaut « auto ») :
  - compact : un texte au format du rapport « A:<auteur>|D:<12 chiffres>|H:<40 hex> » est codé sans perte sur
    48 octets au lieu de 80 (payload.py) : nettement plus robuste ;
  - text : n'importe quel texte, complété à --bytes (80 par défaut, comme l'original) ;
  - auto : compact si le texte s'y prête, sinon text. À la lecture, « auto » essaie les deux.

Différences pratiques avec l'outil d'origine :
  - la STÉRÉO est conservée : le filigrane est calculé sur le mélange mono (L+R)/2 puis le MÊME résidu est ajouté
    aux deux canaux (composante centrale) ; la lecture mélange en mono ;
  - pas de débordement int16 : l'original fait (x * 32768).astype(int16), ce qui transforme +1,0 en -32768
    (clic) ; ici ffmpeg convertit en entier avec saturation ;
  - format de sortie choisi par l'extension (.wav/.flac sans perte, .mp3 320k, .m4a AAC 256k).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from dataclasses import replace

import numpy as np

from . import improved as I
from . import payload as P

class Refus(ValueError):
    """Entrée impossible à traiter ; .en : le même message en anglais."""

    def __init__(self, fr, en):
        super().__init__(fr)
        self.en = en


ENC = {".wav": ["-c:a", "pcm_s16le"], ".flac": ["-c:a", "flac"],
       ".mp3": ["-c:a", "libmp3lame", "-b:a", "320k"], ".m4a": ["-c:a", "aac", "-b:a", "256k"]}


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                          "stream=sample_rate,channels", "-of", "json", path], capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip())
    st = (json.loads(out.stdout).get("streams") or [None])[0]
    if st is None:
        raise Refus(f"aucune piste audio dans {path}", f"no audio track in {path}")
    return int(st["sample_rate"]), int(st["channels"])


def load(path, mono=False):
    sr, ch = probe(path)
    ch = 1 if mono else ch
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", str(ch), "-f", "f32le", "-"],
                       capture_output=True)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.decode(errors="replace"))
    x = np.frombuffer(p.stdout, dtype="<f4").reshape(-1, ch).astype(np.float64)
    return x, sr


def save(path, x, sr):
    ext = os.path.splitext(path)[1].lower()
    if ext not in ENC:
        raise Refus(f"extension non gérée : {ext} (choix : {', '.join(ENC)})", f"unsupported extension: {ext} (choose from {', '.join(ENC)})")
    ch = x.shape[1]
    p = subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(sr), "-ac", str(ch), "-i", "-",
                        *ENC[ext], path], input=np.ascontiguousarray(x, dtype="<f4").tobytes(), capture_output=True)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.decode(errors="replace"))


PROFILS = {"standard": I.BEST, "robuste": I.ROBUST}     # BEST : turbo R=1/5 + pilotes


def params(key, profil="standard"):
    base = PROFILS[profil]
    return base if key is None else replace(base, key=key)


def preparer_message(texte, octets=80, fmt="auto"):
    """Retourne (octets à insérer, compact?) selon le format demandé (voir l'en-tête)."""
    packed = P.pack(texte)
    if fmt == "compact" and packed is None:
        raise Refus("format compact : le texte doit suivre le format A:<auteur>|D:<12 chiffres>|H:<40 hex minuscules>, "
                    f"auteur <= {P.AUTHOR_MAX} octets UTF-8",
                    "compact format: the text must follow A:<author>|D:<12 digits>|H:<40 lowercase hex>, "
                    f"author <= {P.AUTHOR_MAX} UTF-8 bytes")
    compact = fmt == "compact" or (fmt == "auto" and packed is not None)
    if compact:
        return packed, True
    data = texte.encode("utf-8")
    if len(data) > octets:
        raise Refus(f"message de {len(data)} octets > {octets}", f"message of {len(data)} bytes > {octets}")
    return data.ljust(octets, b" "), False


def inserer_signal(x, sr, texte, octets=80, key=None, fmt="auto", profil="standard"):
    """x : (échantillons, canaux) float. Retourne (signal marqué écrêté, infos)."""
    payload, compact = preparer_message(texte, octets, fmt)
    mix = x.mean(axis=1)
    wm, info = I.embed(mix, sr, payload, params(key, profil))
    resid = wm.astype(np.float64) - mix
    y = x + resid[:, None]
    n_clip = int(np.sum(np.abs(y) > 1.0))
    y = np.clip(y, -1.0, 1.0)
    return y, {"fréquence": sr, "canaux": x.shape[1], "durée_s": round(len(x) / sr, 2),
               "format": "compact" if compact else "texte", "octets_insérés": len(payload),
               "répétitions_du_message": round(info["repetitions"], 1),
               "échantillons_écrêtés": n_clip}


def inserer(src, dst, texte, octets=80, key=None, fmt="auto", profil="standard"):
    x, sr = load(src)
    y, info = inserer_signal(x, sr, texte, octets, key, fmt, profil)
    save(dst, y, sr)
    return {"fichier": dst, **info}


def extraire_signal(mono, sr, octets=80, key=None, fmt="auto", profil="auto"):
    """mono : signal 1-D float. Même résultat que extraire() sur le fichier correspondant."""
    lengths = {"auto": [P.PACKED_LEN, octets], "compact": [P.PACKED_LEN], "texte": [octets]}[fmt]
    lengths = list(dict.fromkeys(lengths))
    best = None
    for pr in (["standard", "robuste"] if profil == "auto" else [profil]):
        ok, msg, inf = I.extract_any(mono, sr, lengths, params(key, pr))
        if best is None or ok or inf.get("pilot_z", 0.0) > best[2].get("pilot_z", 0.0):
            best = (ok, msg, inf, pr)
        if ok:
            break
    ok, msg, inf, pr = best
    texte, trouve_fmt = None, None
    if ok:
        if inf.get("n_bytes") == P.PACKED_LEN and fmt != "texte":
            texte, trouve_fmt = P.unpack(msg), "compact"
        if texte is None:
            texte, trouve_fmt = msg.decode("utf-8", errors="replace").rstrip(), "texte"
    return {"trouvé": bool(ok), "message": texte if ok else None, "format": trouve_fmt,
            "recherche_synchro": bool(inf.get("searched")), "décalage_échantillons": inf.get("offset"),
            "score_pilotes": round(float(inf.get("pilot_score", 0.0)), 3),
            "z_pilotes": round(float(inf.get("pilot_z", 0.0)), 1), "profil": pr if ok else None}


def extraire(path, octets=80, key=None, fmt="auto", profil="auto"):
    x, sr = load(path, mono=True)
    return extraire_signal(x[:, 0], sr, octets, key, fmt, profil)


CLES_EN = {"fichier": "file", "fréquence": "sample_rate", "canaux": "channels", "durée_s": "duration_s", "format": "format",
           "octets_insérés": "message_bytes", "répétitions_du_message": "copies", "échantillons_écrêtés": "clipped_samples",
           "trouvé": "found", "message": "message", "recherche_synchro": "sync_searched", "décalage_échantillons": "offset_samples",
           "score_pilotes": "pilot_score", "z_pilotes": "pilot_z", "profil": "profile"}
VALEURS_EN = {"texte": "text", "robuste": "robust"}
VALEURS_FR = {b: a for a, b in VALEURS_EN.items()}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m murmark", description="Murmark: hide a message in a sound, read it back.")
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="{embed,extract}")
    a = sub.add_parser("embed", aliases=["inserer"], help="write a message into a sound")
    a.add_argument("entree", metavar="input", help="any audio file that ffmpeg can read")
    a.add_argument("sortie", metavar="output", help=f"file to write ({', '.join(ENC)})")
    a.add_argument("--text", "--texte", dest="texte", required=True, help="the message")
    b = sub.add_parser("extract", aliases=["extraire"], help="read the message of a sound")
    b.add_argument("fichier", metavar="file")
    for x, defaut, choix in ((a, "standard", ["standard", "robust", "robuste"]), (b, "auto", ["auto", "standard", "robust", "robuste"])):
        x.add_argument("--key", "--cle", dest="cle", default=None, help="secret key (the default one is public: it is in the source code)")
        x.add_argument("--format", default="auto", choices=["auto", "compact", "text", "texte"], help="message format (default: auto)")
        x.add_argument("--bytes", "--octets", dest="octets", type=int, default=80, help="length of a free text (default: 80)")
        x.add_argument("--profile", "--profil", dest="profil", default=defaut, choices=choix, help=f"strength (default: {defaut})")
    args = ap.parse_args(argv)
    fr = args.cmd in ("inserer", "extraire")
    fmt, profil = VALEURS_FR.get(args.format, args.format), VALEURS_FR.get(args.profil, args.profil)
    try:
        if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
            raise Refus("ffmpeg est introuvable : installez-le et ajoutez-le au PATH", "ffmpeg not found: install it and add it to the PATH")
        if args.cmd in ("embed", "inserer"):
            res = inserer(args.entree, args.sortie, args.texte, args.octets, args.cle, fmt, profil)
        else:
            res = extraire(args.fichier, args.octets, args.cle, fmt, profil)
    except (ValueError, RuntimeError, OSError) as e:
        print(f"erreur : {e}" if fr else f"error: {getattr(e, 'en', e)}", file=sys.stderr)
        return 2
    if res.get("répétitions_du_message", 1) < 1:
        print("attention : son trop court pour une copie entière du message" if fr else
              "warning: the sound is too short for one full copy of the message", file=sys.stderr)
    if not fr:
        res = {CLES_EN[k]: VALEURS_EN.get(v, v) if k in ("format", "profil") else v for k, v in res.items()}
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0 if res.get("trouvé", res.get("found", True)) else 1


if __name__ == "__main__":
    sys.exit(main())
