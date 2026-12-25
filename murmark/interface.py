"""Interface web locale : une ligne par état du son (original, marqué, attaqué, message lu), sonagrammes
synchronisés, attaques réglées en direct, lecture du message, banc d'essai.

Lancement, depuis le dossier du projet :
    python -m murmark
puis http://127.0.0.1:8765 (le navigateur s'ouvre tout seul, sauf avec --no-browser).

La page est dans murmark/web/ (index.html, app.css, i18n.js et les modules *.js), sans bibliothèque externe
ni ressource en ligne. Le serveur n'écoute que sur 127.0.0.1 ; les sons de travail sont écrits dans un dossier
temporaire : la page rend ceux qui ne servent plus (/api/oublier), le reste est effacé à l'arrêt.

Méthodes :
  - « optimisee » : Murmark (improved.py) par les fonctions de cli.py (stéréo conservée, écrêtage au lieu du
    débordement int16), profil « standard » (I.BEST) ou « robuste » (I.ROBUST) ;
  - « dct », « dwt_dct » : le code ORIGINAL du rapport (rapport6.py, par original_adapter.py), boucle
    d'adaptation de alpha comprise ; seul l'export WAV diffère (écrêtage).
Les attaques s'appliquent au mélange mono, comme la lecture (qui travaille en mono).

Langues : la page est en anglais par défaut, ou en français (sélecteur EN | FR, ou --lang fr). Le serveur
envoie chaque libellé et chaque message d'erreur dans les deux langues ({"fr": ..., "en": ...}).
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import uuid
import webbrowser
import zlib
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

import numpy as np

from . import attacks_ext as A
from . import cli
from . import sons

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WEB = os.path.join(HERE, "web")
SONS = os.path.join(ROOT, "sons")           # facultatif : vos sons, proposés à côté de ceux du programme
PORT = 8765
MAX_UPLOAD = 400 * 1024 * 1024
AUDIO_EXT = (".wav", ".mp3", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".wma", ".aiff")
ID_RE = re.compile(r"^[0-9a-f]{32}$")
STATIC_RE = re.compile(r"^[a-z0-9_-]+\.(css|js|svg|png|ico)$")
CTYPES = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml",
          ".png": "image/png", ".ico": "image/x-icon", ".html": "text/html; charset=utf-8"}
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "media-src 'self' blob:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
ORIG_LEN = 80                    # la méthode d'origine complète le texte à 80 caractères
SEUIL_Z = 7.0                    # z des pilotes à partir duquel un filigrane illisible est annoncé. La recherche du décalage
                                 # garde le meilleur de très nombreux essais : sans filigrane, z monte jusqu'à 5,5 (150 mesures)
JOB = threading.Lock()           # un calcul lourd à la fois (l'original utilise le générateur global de numpy)

# Bandes de tatouage. Murmark : Params.f_lo / f_hi (explicite). D'origine : indices 33-66 % de la DCT
# d'un segment de 2048 (DCT) ou de cA, 1024 coefficients (DWT+DCT), soit f = k * fs / 4096 ; pour la
# DWT de Haar, la correspondance cA <-> 0..fs/4 n'est qu'approchée (filtre non idéal).
def L(fr, en=None):
    """Texte bilingue envoyé à la page, qui affiche la langue choisie (anglais par défaut)."""
    return {"fr": fr, "en": fr if en is None else en}


def _tr(x, lang="en"):
    return (x.get(lang) or x.get("fr")) if isinstance(x, dict) else x


METHODES = {
    "optimisee": {"nom": L("Murmark"),
                  "detail": L("MDCT · STDM-QIM · turbo R=1/5 · pilotes", "MDCT · STDM-QIM · turbo R=1/5 · pilots"),
                  "bande_hz": [600.0, 4200.0], "approx": False, "code": "improved.py"},
    "dct": {"nom": L("DCT d'origine", "Baseline DCT"),
            "detail": L("DCT 2048 · 5 coefficients par bit · Hamming(7,4) + CRC-32",
                        "DCT 2048 · 5 coefficients per bit · Hamming(7,4) + CRC-32"),
            "bande_rel": [675 / 4096, 1351 / 4096], "approx": False, "code": "rapport6.py"},
    "dwt_dct": {"nom": L("DWT+DCT d'origine", "Baseline DWT+DCT"),
                "detail": L("Haar niveau 1 (cA) · DCT · Hamming(7,4) + CRC-32",
                            "Haar level 1 (cA) · DCT · Hamming(7,4) + CRC-32"),
                "bande_rel": [337 / 4096, 675 / 4096], "approx": True, "code": "rapport6.py"},
}
PROFILS = {"standard": L("Standard"), "robuste": L("Robuste (+3 dB)", "Robust (+3 dB)")}


class Erreur(Exception):
    """Erreur à montrer telle quelle dans l'interface (texte français, et anglais si fourni)."""

    def __init__(self, fr, en=None):
        super().__init__(fr)
        self.texte = L(fr, en)


# --------------------------------------------------------------------------------------
# pistes audio (fichiers WAV 16 bits dans un dossier temporaire)
# --------------------------------------------------------------------------------------
PREFIXE, NUMERO = "murmark_", "serveur.pid"


def _en_vie(pid):
    """Vrai si un processus porte encore ce numéro."""
    if os.name == "nt":
        import ctypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x1000, False, pid)              # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ctypes.get_last_error() == 5            # accès refusé : il existe
        code = ctypes.c_ulong()
        k.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code))
        k.CloseHandle(ctypes.c_void_p(h))
        return code.value == 259                           # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def effacer_anciens(racine=None):
    """Dossiers temporaires laissés par un serveur arrêté de force (fenêtre fermée) : effacés au démarrage suivant."""
    racine, effaces = racine or tempfile.gettempdir(), []
    for nom in os.listdir(racine):
        d = os.path.join(racine, nom)
        if not nom.startswith(PREFIXE) or not os.path.isdir(d):
            continue
        try:
            with open(os.path.join(d, NUMERO), encoding="ascii") as f:
                perime = not _en_vie(int(f.read()))
        except (OSError, ValueError):                      # sans numéro (version plus ancienne) : un jour sans changement
            perime = time.time() - os.path.getmtime(d) > 86400
        if perime:
            shutil.rmtree(d, ignore_errors=True)
            effaces.append(nom)
    return effaces


class Pistes:
    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix=PREFIXE)
        with open(os.path.join(self.dir, NUMERO), "w", encoding="ascii") as f:
            f.write(str(os.getpid()))
        self.items = {}
        self.a_effacer = []
        self.lock = threading.Lock()
        self._exemples, self._verrou_exemples = None, threading.Lock()

    def chemin(self, pid):
        return os.path.join(self.dir, pid + ".wav")

    def ajouter(self, x, sr, **meta):
        pid = uuid.uuid4().hex
        x = np.asarray(x, dtype=np.float64)
        x2 = x[:, None] if x.ndim == 1 else x
        cli.save(self.chemin(pid), x2, int(sr))            # ffmpeg : entier 16 bits avec saturation
        meta.update(id=pid, sr=int(sr), canaux=int(x2.shape[1]), duree_s=round(len(x2) / sr, 3))
        with self.lock:
            self.items[pid] = meta
        return meta

    def oublier(self, pid):
        """Efface une piste remplacée (réglages en direct : une version par mouvement de curseur)."""
        with self.lock:
            source = (self.items.pop(pid, None) or {}).get("fichier")
            self.a_effacer.append(self.chemin(pid))
            if source and os.path.dirname(os.path.abspath(source)) == os.path.abspath(self.dir):
                self.a_effacer.append(source)       # copie d'un fichier envoyé (jamais l'original de l'utilisateur)
            reste = []
            for f in self.a_effacer:
                try:
                    os.remove(f)
                except FileNotFoundError:
                    pass
                except OSError:                 # encore lue par le navigateur : nouvel essai plus tard
                    reste.append(f)
            self.a_effacer = reste
        with _MONO_LOCK:
            _MONO.pop(pid, None)

    def get(self, pid):
        if not isinstance(pid, str) or not ID_RE.match(pid):
            raise Erreur("piste inconnue", "unknown track")
        with self.lock:
            m = self.items.get(pid)
        if m is None:
            raise Erreur("piste inconnue : le serveur a sans doute redémarré, rechargez la page",
                         "unknown track: the server has probably restarted, reload the page")
        return m

    def exemples(self):
        """Sons proposés par la page : ceux que le programme fabrique, puis ceux du dossier sons/ s'il existe.

        Les premiers sont écrits dans un sous-dossier : oublier() n'efface que les fichiers du dossier lui-même."""
        with self._verrou_exemples:
            if self._exemples is None:
                out, d = [], os.path.join(self.dir, "exemples")
                os.makedirs(d, exist_ok=True)
                for nom, x in sons.fabriquer():
                    out.append({"cle": "programme/" + nom, "nom": nom, "chemin": os.path.join(d, nom + ".wav"),
                                "dossier": L("Sons fabriqués par le programme", "Sounds made by the program")})
                    cli.save(out[-1]["chemin"], x, sons.SR)
                for f in sorted(os.listdir(SONS)) if os.path.isdir(SONS) else []:
                    if f.lower().endswith(AUDIO_EXT):
                        out.append({"cle": "sons/" + f, "nom": f, "chemin": os.path.join(SONS, f),
                                    "dossier": L("Dossier sons", "“sons” folder")})
                for e in out:
                    try:
                        e.update(_sonde(e["chemin"]))
                    except Exception:
                        e.update(duree_s=None, sr=None, canaux=None)
                self._exemples = out
            return self._exemples


PISTES = None
_MONO = OrderedDict()            # pid -> (mono float32, sr) des dernières pistes utilisées
_MONO_LOCK = threading.Lock()


def mono(pid):
    PISTES.get(pid)
    with _MONO_LOCK:
        v = _MONO.get(pid)
        if v is not None:
            _MONO.move_to_end(pid)
            return v
    x, sr = cli.load(PISTES.chemin(pid), mono=True)
    v = (np.ascontiguousarray(x[:, 0], dtype=np.float32), int(sr))   # 16 bits : exact en float32
    with _MONO_LOCK:
        _MONO[pid] = v
        while len(_MONO) > 5:
            _MONO.popitem(last=False)
    return v


def _stem(nom):
    s = os.path.splitext(os.path.basename(nom))[0]
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("_")[:60] or "son"


# --------------------------------------------------------------------------------------
# images calculées : forme d'onde (crêtes + RMS) et sonagramme à fréquences logarithmiques
# --------------------------------------------------------------------------------------
DB_BAS = -140.0
F_MIN = 30.0


# Sonagramme multirésolution : fenêtre longue dans le grave (traits de fréquence nets), courte dans l'aigu
# (attaques nettes), avec un fondu d'une demi-octave de part et d'autre de chaque raccord. Niveaux : un sinus
# pleine échelle vaut 0 dB quelle que soit la fenêtre.
RESOLUTIONS = [(8192, 420.0), (4096, 1700.0), (2048, 6800.0), (1024, None)]      # (taille, limite haute en Hz)


def _niveaux(x, sr, centres, span, nfft, fc, larg):
    """Niveau (dB) aux fréquences fc (bandes de largeur larg, Hz) pour chaque instant de centres."""
    from scipy import fft as sfft
    xp = x if len(x) >= nfft else np.pad(x, (0, nfft - len(x)))
    sw = np.lib.stride_tricks.sliding_window_view(xp, nfft)
    win = np.hanning(nfft).astype(np.float32)
    K = int(min(6, max(1, span // (nfft // 2))))                 # moyenne de K trames si l'écart le permet
    offs = (np.arange(K) + 0.5) / K * span - span / 2
    st = np.clip(np.round(centres[:, None] + offs[None, :] - nfft / 2), 0, len(xp) - nfft).astype(np.int64)
    pas = sr / nfft
    k0 = max(0, int(math.floor((fc[0] - larg[0]) / pas)) - 1)
    k1 = min(nfft // 2 + 1, int(math.ceil((fc[-1] + larg[-1]) / pas)) + 2)
    P = np.empty((len(centres), k1 - k0), np.float32)
    bloc = max(1, (1 << 21) // (nfft * K))
    for a in range(0, len(centres), bloc):
        F = sfft.rfft(sw[st[a:a + bloc].reshape(-1)] * win, axis=1, workers=4)[:, k0:k1]
        P[a:a + bloc] = (F.real ** 2 + F.imag ** 2).reshape(-1, K, k1 - k0).mean(axis=1)
    pos = fc / pas - k0
    n = larg / pas
    # bandes plus larges qu'une raie : puissance moyenne ; plus étroites : interpolation des dB entre raies
    cs = np.concatenate([np.zeros((len(P), 1)), np.cumsum(P, axis=1, dtype=np.float64)], axis=1)
    m = P.shape[1]

    def integrale(u):
        u = np.clip(u + 0.5, 0, m)
        i = np.minimum(u.astype(np.int64), m - 1)
        return cs[:, i] + (u - i) * P[:, i]
    large = 10 * np.log10(np.maximum((integrale(pos + n / 2) - integrale(pos - n / 2)) / np.maximum(n, 1e-6), 1e-30))
    L = 10 * np.log10(np.maximum(P, 1e-30))
    i = np.clip(np.floor(pos).astype(np.int64), 0, max(m - 2, 0))
    u = np.clip(pos - i, 0, 1)
    fin = L[:, i] * (1 - u) + L[:, np.minimum(i + 1, m - 1)] * u
    w = np.clip((n - 0.8) / 0.8, 0, 1)
    return (large * w + fin * (1 - w)) - 20 * math.log10(nfft / 4)


def sonagramme(x, sr, i0, i1, cols, rows, fmin=F_MIN):
    """Niveaux en dB (rows, cols), lignes du haut (aigu) vers le bas (grave), fréquences logarithmiques."""
    span = (i1 - i0) / cols
    centres = i0 + (np.arange(cols) + 0.5) * span
    b = np.geomspace(fmin, sr / 2, rows + 1)
    fc, larg = np.sqrt(b[1:] * b[:-1]), np.diff(b)
    somme = np.zeros((cols, rows), np.float64)
    bas = None
    for nfft, haut in RESOLUTIONS:
        poids = np.ones(rows)
        if bas:
            poids *= np.clip(np.log2(fc / bas) + 0.5, 0, 1)
        if haut and haut < sr / 2:
            poids *= 1 - np.clip(np.log2(fc / haut) + 0.5, 0, 1)
        r = np.flatnonzero(poids > 0)
        if len(r):
            somme[:, r] += _niveaux(x, sr, centres, span, nfft, fc[r], larg[r]) * poids[r]
        if not haut or haut >= sr / 2:
            break
        bas = haut
    return somme.T[::-1]


def _cretes(seg, cols):
    if len(seg) >= cols:
        e = np.linspace(0, len(seg), cols + 1).astype(np.int64)[:-1]
        mn, mx = np.minimum.reduceat(seg, e), np.maximum.reduceat(seg, e)
        cnt = np.diff(np.append(e, len(seg)))
        rms = np.sqrt(np.add.reduceat(seg.astype(np.float64) ** 2, e) / np.maximum(cnt, 1))
    else:
        idx = np.minimum((np.arange(cols) * len(seg) / cols).astype(np.int64), len(seg) - 1)
        mn = mx = seg[idx]
        rms = np.abs(seg[idx]).astype(np.float64)
    return (np.round(np.clip(np.stack([mn, mx], axis=1), -1.0, 1.0) * 127).astype(np.int8),
            np.round(np.clip(rms, 0, 1) * 255).astype(np.uint8))


def image(pid, t0=None, t1=None, cols=1400, rows=256):
    """Image d'une piste pour la page : (métadonnées, octets = crêtes int8 ×2, RMS uint8, niveaux uint8)."""
    x, sr = mono(pid)
    n, dur = len(x), len(x) / sr
    t0 = 0.0 if t0 is None else min(max(float(t0), 0.0), dur)
    t1 = dur if t1 is None else min(max(float(t1), t0), dur)
    cols, rows = int(min(max(int(cols), 32), 4096)), int(min(max(int(rows), 24), 640))
    i0 = min(int(t0 * sr), max(n - 1, 0))
    i1 = min(max(int(math.ceil(t1 * sr)), i0 + 2), n)
    crete, rms = _cretes(x[i0:i1], cols)
    db = sonagramme(x, sr, i0, i1, cols, rows)
    q = np.clip(np.round((db - DB_BAS) / -DB_BAS * 255), 0, 255).astype(np.uint8)
    meta = {"piste": pid, "duree": dur, "sr": sr, "t0": i0 / sr, "t1": i1 / sr, "cols": cols, "rows": rows,
            "fmin": F_MIN, "fmax": sr / 2, "db_bas": DB_BAS}
    return meta, crete.tobytes() + rms.tobytes() + np.ascontiguousarray(q).tobytes()


def _png_encre(alpha):
    """PNG en niveaux de gris + transparence : encre noire, densité = alpha (la page choisit le papier)."""
    h, w = alpha.shape
    lignes = np.zeros((h, 1 + 2 * w), np.uint8)
    lignes[:, 2::2] = alpha
    bloc = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))   # noqa: E731
    return (b"\x89PNG\r\n\x1a\n" + bloc(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 4, 0, 0, 0))
            + bloc(b"IDAT", zlib.compress(lignes.tobytes(), 6)) + bloc(b"IEND", b""))


_VIGNETTES = {}
_VIGNETTES_LOCK = threading.Lock()


def vignette(i, cols=264, rows=60):
    """Sonagramme miniature d'un exemple (calculé une fois, sur le son réduit à 22 kHz)."""
    ex = PISTES.exemples()
    if not 0 <= i < len(ex):
        raise Erreur("exemple inconnu", "unknown example")
    with _VIGNETTES_LOCK:
        if i not in _VIGNETTES:
            p = subprocess.run(["ffmpeg", "-v", "error", "-i", ex[i]["chemin"], "-ac", "1", "-ar", "22050", "-f", "f32le", "-"],
                               capture_output=True)
            x = np.frombuffer(p.stdout, dtype="<f4")
            if p.returncode != 0 or len(x) < 2048:
                raise Erreur("exemple illisible", "unreadable example")
            db = sonagramme(x, 22050, 0, len(x), cols, rows, fmin=60.0)
            db = db + np.linspace(5, 0, rows)[:, None] * 3 / 5 * math.log2(11025 / 60) / 5   # aigus un peu relevés
            haut = np.percentile(db, 99.5)
            d = np.clip((db - haut + 62) / 62, 0, 1)
            _VIGNETTES[i] = _png_encre(np.round(255 * d ** 1.25).astype(np.uint8))
        return _VIGNETTES[i]


# --------------------------------------------------------------------------------------
# ouverture d'un son
# --------------------------------------------------------------------------------------
def _sonde(path):
    p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                        "stream=sample_rate,channels:format=duration", "-of", "json", path],
                       capture_output=True, text=True)
    d = json.loads(p.stdout or "{}")
    st = (d.get("streams") or [{}])[0]
    return {"duree_s": round(float(d.get("format", {}).get("duration", 0) or 0), 1),
            "sr": int(st.get("sample_rate", 0) or 0), "canaux": int(st.get("channels", 0) or 0)}


def charger_source(path, nom, role="source"):
    x, sr = cli.load(path)
    if len(x) < sr:
        raise Erreur("son trop court (moins d'une seconde)", "sound too short (less than one second)")
    with open(path, "rb") as f:
        sha1 = hashlib.sha1(f.read()).hexdigest()
    return PISTES.ajouter(x, sr, nom=nom, role=role, fichier=path, sha1=sha1, octets=os.path.getsize(path),
                          libelles=[], texte=None, methode=None, profil=None, cle=None,
                          telecharger=_stem(nom) + ".wav")


# --------------------------------------------------------------------------------------
# méthode d'origine (code du rapport, non modifié)
# --------------------------------------------------------------------------------------
def _ctx_origine():
    from .original_adapter import make_context
    return make_context()


def _verifier_texte_origine(texte):
    if not texte.strip():
        raise Erreur("message vide", "empty message")
    if not texte.isascii() or len(texte) > ORIG_LEN:
        raise Erreur(f"la méthode d'origine suppose un texte ASCII de {ORIG_LEN} caractères au plus "
                     f"(ici {len(texte)} caractère(s){'' if texte.isascii() else ', non ASCII'})",
                     f"the baseline method expects an ASCII text of at most {ORIG_LEN} characters "
                     f"(here {len(texte)} character(s){'' if texte.isascii() else ', non-ASCII'})")


def inserer_origine(path, texte, methode):
    _verifier_texte_origine(texte)
    ctx = _ctx_origine()
    w = ctx.watermarker
    log = io.StringIO()
    with contextlib.redirect_stdout(log):
        audio, sr, fmt = w.audio_to_numpy(path)
        try:
            wm, alpha = w.embed_watermark_with_test(
                (audio, sr), texte, method="DCT" if methode == "dct" else "DWT+DCT", fmt=fmt,
                dwt_level=w.dwt_level, dwt_wavelet=w.dwt_wavelet, dwt_coeff_type=w.dwt_coeff_type)
        except ValueError as e:
            raise Erreur(f"méthode d'origine : {e}", f"baseline method: {e}")
    seg = len(audio) // w.segment_length
    redondance = seg // (((ORIG_LEN + 4) * 8 + 3) // 4 * 7)
    info = {"alpha_final": round(float(alpha), 3), "tentatives_alpha": log.getvalue().count("Tentative avec"),
            "redondance": int(redondance),
            "mode": L("direct, sans Hamming ni CRC (son court)", "direct, no Hamming or CRC (short sound)")
            if redondance < 1 else L("Hamming(7,4) + CRC-32"), "format_source": fmt, "octets_insérés": ORIG_LEN}
    return np.asarray(audio, np.float64), np.asarray(wm, np.float64), sr, info


def extraire_origine(x, methode):
    ctx = _ctx_origine()
    w = ctx.watermarker
    log = io.StringIO()
    err = None
    txt = ""
    with contextlib.redirect_stdout(log):
        try:
            if methode == "dct":
                txt = w.extract_watermark(x, ORIG_LEN, modulation_strength=w.modulation_strength)
            else:
                txt = w.extract_watermark_dwt_dct(x, ORIG_LEN, modulation_strength=w.modulation_strength,
                                                  dwt_level=w.dwt_level, dwt_wavelet=w.dwt_wavelet,
                                                  dwt_coeff_type=w.dwt_coeff_type)
        except Exception as e:                      # l'original compte aussi une exception comme un échec
            err = f"{type(e).__name__}: {e}"
    s = log.getvalue()
    crc = "ok" if "CRC vérifié avec succès" in s else ("echec" if "CRC non vérifié" in s else "absent")
    return txt, crc, err


# --------------------------------------------------------------------------------------
# attaques : préréglages (banc d'essai) et types réglables (laboratoire)
# --------------------------------------------------------------------------------------
def _att_orig():
    from .original_adapter import load_original
    return load_original().AudioAttacker


def _bruit_relatif(snr_db, seed):
    def f(x, sr):
        x = np.asarray(x, np.float64)
        s = math.sqrt(float(np.mean(x ** 2))) * 10 ** (-snr_db / 20)
        return x + np.random.default_rng(seed).normal(0, s, len(x)), sr
    return f


def _bruit_absolu(sigma, seed=7):
    def f(x, sr):
        return np.asarray(x, np.float64) + np.random.default_rng(seed).normal(0, sigma, len(x)), sr
    return f


def _reech_aller_retour(cible):
    def f(x, sr):
        return np.asarray(_att_orig().resample(np.asarray(x, np.float64), sr, int(cible)), np.float64), sr
    return f


def _vitesse(pct):
    def f(x, sr):
        import librosa
        y = librosa.resample(np.asarray(x, np.float32), orig_sr=float(sr), target_sr=float(sr) / (1 + pct / 100))
        return np.asarray(y, np.float64), sr
    return f


PRESETS = [   # (clé, libellé, groupe, description, fonction)
    ("aucune", L("Aucune (fichier marqué tel quel)", "None (watermarked file as is)"), "reference",
     L("Contrôle : extraction sans attaque.", "Control: extraction without any attack."),
     lambda x, sr: (x, sr)),
    ("mp3_128k", L("MP3 128 kb/s"), "rapport",
     L("Code d'origine du rapport (pydub/ffmpeg).", "The report's original code (pydub/ffmpeg)."),
     lambda x, sr: (_att_orig().mp3_compression(x, sr, "128k"), sr)),
    ("aac_128k", L("AAC 128 kb/s"), "rapport",
     L("Code d'origine du rapport (conteneur m4a).", "The report's original code (m4a container)."),
     lambda x, sr: (_att_orig().aac_compression(x, sr, "128k"), sr)),
    ("passe_haut_500", L("Passe-haut 500 Hz", "High-pass 500 Hz"), "rapport",
     L("Code d'origine : Butterworth d'ordre 6, aller-retour.", "Original code: 6th-order Butterworth, forward-backward."),
     lambda x, sr: (_att_orig().highpass_filter(x, sr, 500), sr)),
    ("reech_moitie", L("Rééchantillonnage fs/2", "Resampling to fs/2"), "rapport",
     L("Code d'origine : vers fs/2 puis retour à fs.", "Original code: down to fs/2, then back to fs."),
     lambda x, sr: (_att_orig().resample(x, sr, sr // 2), sr)),
    ("bruit_0005", L("Bruit blanc σ = 0,005", "White noise σ = 0.005"), "rapport",
     L("Même bruit que le rapport (graine fixe).", "Same noise as the report (fixed seed)."),
     _bruit_absolu(0.005, 7)),
    ("mp3_64k", L("MP3 64 kb/s"), "compression", L("ffmpeg libmp3lame."), A.mp3("64k")),
    ("mp3_32k", L("MP3 32 kb/s"), "compression",
     L("ffmpeg libmp3lame, débit très bas.", "ffmpeg libmp3lame, very low bitrate."), A.mp3("32k")),
    ("aac_48k", L("AAC 48 kb/s"), "compression", L("ffmpeg aac, conteneur m4a.", "ffmpeg aac, m4a container."),
     A.aac_m4a("48k")),
    ("opus_24k", L("Opus 24 kb/s"), "compression",
     L("Codec de la voix sur IP et du streaming.", "The codec of voice over IP and streaming."), A.opus("24k")),
    ("bruit_snr15", L("Bruit 15 dB sous le signal", "Noise 15 dB below the signal"), "bruit",
     L("Bruit blanc relatif au niveau du son.", "White noise relative to the sound level."),
     _bruit_relatif(15, 8)),
    ("bruit_snr10", L("Bruit 10 dB sous le signal", "Noise 10 dB below the signal"), "bruit",
     L("Bruit blanc relatif, très audible.", "Relative white noise, clearly audible."),
     _bruit_relatif(10, 10)),
    ("passe_bas_4k", L("Passe-bas 4 kHz", "Low-pass 4 kHz"), "filtre", L("Butterworth d'ordre 6.", "6th-order Butterworth."),
     A.lowpass(4000)),
    ("passe_bande", L("Passe-bande 500 Hz – 4 kHz", "Band-pass 500 Hz – 4 kHz"), "filtre",
     L("Qualité « téléphone ».", "“Telephone” quality."), A.bandpass(500, 4000)),
    ("volume_05", L("Volume × 0,5", "Volume × 0.5"), "filtre", L("Gain de −6 dB.", "−6 dB gain."), A.gain(0.5)),
    ("coupe_debut", L("Coupe des 1,37 premières s", "Cut of the first 1.37 s"), "desynchro",
     L("Montage : le début du son est supprimé.", "Editing: the beginning of the sound is removed."),
     A.crop_start(1.37)),
    ("aac_brut", L("AAC 128 kb/s brut (décalé)", "Raw AAC 128 kb/s (shifted)"), "desynchro",
     L("Fichier .aac sans liste d'édition : le décodeur garde les échantillons d'amorçage.",
       ".aac file without an edit list: the decoder keeps the priming samples."), A.aac_adts("128k")),
    ("reech_48k", L("Conversion en 48 kHz", "Conversion to 48 kHz"), "desynchro",
     L("Fréquence d'échantillonnage changée et conservée.", "Sample rate changed and kept."),
     A.resample_keep(48000)),
    ("combo", L("MP3 128k + bruit + volume", "MP3 128k + noise + volume"), "combinaison",
     L("MP3 128k, bruit σ = 0,002, volume × 0,8.", "MP3 128k, noise σ = 0.002, volume × 0.8."),
     A.chain(A.mp3("128k"), A.noise(0.002, seed=99), A.gain(0.8))),
]
PRE = {a[0]: a for a in PRESETS}
GROUPES = {"reference": L("Référence", "Reference"), "rapport": L("Attaques du rapport", "Report attacks"),
           "compression": L("Compression plus forte", "Stronger compression"),
           "bruit": L("Bruit relatif au signal", "Noise relative to the signal"),
           "filtre": L("Filtrage et volume", "Filtering and volume"),
           "desynchro": L("Désynchronisation", "Desynchronization"), "combinaison": L("Combinaison", "Combination")}
GROUPES_TYPES = {"codecs": L("Codecs"), "bruit": L("Bruit", "Noise"), "filtres": L("Filtres", "Filters"),
                 "niveau": L("Niveau et temps", "Level and time")}


def _p(cle, libelle, defaut, unite="", mini=None, maxi=None, pas=None, valeurs=None, etiquettes=None):
    d = {"cle": cle, "libelle": libelle, "defaut": defaut, "unite": unite}
    if valeurs is not None:
        d.update(type="choix", valeurs=valeurs)
        if etiquettes:
            d["etiquettes"] = etiquettes
    else:
        d.update(type="plage", min=mini, max=maxi, pas=pas)
    return d


_DEBIT = L("Débit", "Bitrate")
_COUPURE = L("Fréquence de coupure", "Cutoff frequency")
_BUTTER = L("Butterworth d'ordre 6 appliqué aller-retour (phase nulle).",
            "6th-order Butterworth applied forward-backward (zero phase).")
TYPES = [
    {"cle": "mp3", "libelle": L("MP3"), "groupe": "codecs",
     "description": L("Encodage puis décodage (ffmpeg, libmp3lame).", "Encode, then decode (ffmpeg, libmp3lame)."),
     "params": [_p("debit", _DEBIT, 128, "kb/s", valeurs=[32, 48, 64, 96, 128, 160, 192, 256, 320])]},
    {"cle": "aac", "libelle": L("AAC"), "groupe": "codecs",
     "description": L("Encodeur AAC de ffmpeg, conteneur m4a.", "ffmpeg's AAC encoder, m4a container."),
     "params": [_p("debit", _DEBIT, 128, "kb/s", valeurs=[32, 48, 64, 96, 128, 192, 256])]},
    {"cle": "aac_brut", "libelle": L("AAC brut (.aac)", "Raw AAC (.aac)"), "groupe": "codecs",
     "description": L("Sans liste d'édition : les échantillons d'amorçage restent, le son est décalé.",
                      "No edit list: the priming samples remain, so the sound is shifted."),
     "params": [_p("debit", _DEBIT, 128, "kb/s", valeurs=[64, 96, 128, 192])]},
    {"cle": "opus", "libelle": L("Opus"), "groupe": "codecs",
     "description": L("Codec de la voix sur IP et du streaming.", "The codec of voice over IP and streaming."),
     "params": [_p("debit", _DEBIT, 32, "kb/s", valeurs=[12, 16, 24, 32, 48, 64, 96, 128])]},
    {"cle": "bruit_relatif", "libelle": L("Bruit relatif", "Relative noise"), "groupe": "bruit",
     "description": L("Bruit blanc gaussien, niveau fixé par rapport à la puissance du son.",
                      "Gaussian white noise, level set relative to the power of the sound."),
     "params": [_p("snr", L("Niveau sous le signal", "Level below the signal"), 20, "dB", 0, 40, 1)]},
    {"cle": "bruit_absolu", "libelle": L("Bruit absolu", "Absolute noise"), "groupe": "bruit",
     "description": L("Bruit blanc gaussien d'écart-type fixe (le rapport utilise σ = 0,005).",
                      "Gaussian white noise with a fixed standard deviation (the report uses σ = 0.005)."),
     "params": [_p("sigma", L("Écart-type σ", "Standard deviation σ"), 0.005, "", 0.0005, 0.05, 0.0005)]},
    {"cle": "passe_bas", "libelle": L("Passe-bas", "Low-pass"), "groupe": "filtres", "description": _BUTTER,
     "params": [_p("fc", _COUPURE, 4000, "Hz", 500, 16000, 100)]},
    {"cle": "passe_haut", "libelle": L("Passe-haut", "High-pass"), "groupe": "filtres", "description": _BUTTER,
     "params": [_p("fc", _COUPURE, 500, "Hz", 50, 4000, 50)]},
    {"cle": "passe_bande", "libelle": L("Passe-bande", "Band-pass"), "groupe": "filtres",
     "description": L("Butterworth d'ordre 6 ; 300–3400 Hz correspond à la téléphonie classique.",
                      "6th-order Butterworth; 300–3400 Hz matches classic telephony."),
     "params": [_p("bas", L("Coupure basse", "Low cutoff"), 500, "Hz", 50, 2000, 50),
                _p("haut", L("Coupure haute", "High cutoff"), 4000, "Hz", 1000, 16000, 100)]},
    {"cle": "volume", "libelle": L("Volume"), "groupe": "niveau",
     "description": L("Gain constant (écrêté à ±1 au besoin).", "Constant gain (clipped to ±1 if needed)."),
     "params": [_p("db", L("Gain"), -6, "dB", -24, 12, 0.5)]},
    {"cle": "coupe", "libelle": L("Coupe du début", "Cut the start"), "groupe": "niveau",
     "description": L("Supprime le début du son : la grille de trames est désynchronisée.",
                      "Removes the beginning of the sound: the frame grid is desynchronized."),
     "params": [_p("s", L("Durée coupée", "Duration cut"), 1.37, "s", 0.01, 10, 0.01)]},
    {"cle": "reech", "libelle": L("Rééchantillonnage", "Resampling"), "groupe": "niveau",
     "description": L("Aller-retour : comme le rapport (retour à la fréquence d'origine). Conservé : nouvelle fréquence.",
                      "Round trip: as in the report (back to the original rate). Kept: new rate."),
     "params": [_p("sr", L("Fréquence cible", "Target rate"), 22050, "Hz",
                   valeurs=[8000, 11025, 16000, 22050, 32000, 44100, 48000, 96000]),
                _p("mode", L("Mode"), "aller-retour", "", valeurs=["aller-retour", "conservé"],
                   etiquettes={"aller-retour": L("aller-retour", "round trip"), "conservé": L("conservé", "kept")})]},
    {"cle": "vitesse", "libelle": L("Vitesse", "Speed"), "groupe": "niveau",
     "description": L("Lecture accélérée ou ralentie, hauteur comprise. Hors du périmètre de la méthode.",
                      "Faster or slower playback, pitch included. Outside the scope of the method."),
     "params": [_p("pct", L("Variation"), 1, "%", -5, 5, 0.1)]},
]
TYP = {t["cle"]: t for t in TYPES}


def _valider(t, params):
    out = {}
    params = params if isinstance(params, dict) else {}
    for d in t["params"]:
        v = params.get(d["cle"], d["defaut"])
        lf, le = d["libelle"]["fr"], d["libelle"]["en"]
        if d["type"] == "choix":
            ok = [c for c in d["valeurs"] if str(c) == str(v)]
            if not ok:
                raise Erreur(f"{lf} : valeur non prévue", f"{le}: unexpected value")
            out[d["cle"]] = ok[0]
        else:
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise Erreur(f"{lf} : nombre attendu", f"{le}: a number is expected")
            if not (d["min"] <= v <= d["max"]) or not math.isfinite(v):
                raise Erreur(f"{lf} : entre {d['min']:g} et {d['max']:g}",
                             f"{le}: between {d['min']:g} and {d['max']:g}")
            out[d["cle"]] = round(v / d["pas"]) * d["pas"]
    return out


def _fr(v, nd=2):
    s = f"{v:.{nd}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s.replace(".", ",").replace("-", "−")


def _en(v, nd=2):
    return _fr(v, nd).replace(",", ".")


def _hz(v):
    """Fréquence telle que la page l'écrit : « 700 Hz », « 4 kHz », « 22,05 kHz », dans les deux langues."""
    return (_fr(v, 0) + " Hz", _en(v, 0) + " Hz") if v < 1000 else (_fr(v / 1000, 3) + " kHz", _en(v / 1000, 3) + " kHz")


def construire(cle, params, sr):
    """Retourne (fonction, libellé bilingue) pour un type réglable du laboratoire."""
    if cle not in TYP:
        raise Erreur(f"attaque inconnue : {cle}", f"unknown attack: {cle}")
    p = _valider(TYP[cle], params)
    if cle in ("mp3", "aac", "aac_brut", "opus"):
        f = {"mp3": A.mp3, "aac": A.aac_m4a, "aac_brut": A.aac_adts, "opus": A.opus}[cle](f"{p['debit']}k")
        lib = TYP[cle]["libelle"]
        return f, L(f"{lib['fr']} {p['debit']} kb/s", f"{lib['en']} {p['debit']} kb/s")
    if cle == "bruit_relatif":
        return _bruit_relatif(p["snr"], 8), L(f"Bruit {_fr(p['snr'], 0)} dB sous le signal",
                                              f"Noise {_en(p['snr'], 0)} dB below the signal")
    if cle == "bruit_absolu":
        return _bruit_absolu(p["sigma"]), L(f"Bruit σ = {_fr(p['sigma'], 4)}", f"Noise σ = {_en(p['sigma'], 4)}")
    nyq = sr / 2
    if cle == "passe_bas":
        if p["fc"] >= nyq:
            lf, le = _hz(nyq)
            raise Erreur(f"coupure au-delà de fs/2 ({lf})", f"cutoff above fs/2 ({le})")
        lf, le = _hz(p["fc"])
        return A.lowpass(p["fc"]), L(f"Passe-bas {lf}", f"Low-pass {le}")
    if cle == "passe_haut":
        lf, le = _hz(p["fc"])
        return _passe_haut(p["fc"]), L(f"Passe-haut {lf}", f"High-pass {le}")
    if cle == "passe_bande":
        if p["bas"] >= p["haut"] or p["haut"] >= nyq:
            raise Erreur("passe-bande : il faut coupure basse < coupure haute < fs/2",
                         "band-pass: low cutoff < high cutoff < fs/2 is required")
        (bf, be), (hf, he) = _hz(p["bas"]), _hz(p["haut"])
        return A.bandpass(p["bas"], p["haut"]), L(f"Passe-bande {bf} à {hf}", f"Band-pass {be} to {he}")
    if cle == "volume":
        sg = "+" if p["db"] > 0 else ""
        return A.gain(10 ** (p["db"] / 20)), L(f"Volume {sg}{_fr(p['db'], 1)} dB", f"Volume {sg}{_en(p['db'], 1)} dB")
    if cle == "coupe":
        return A.crop_start(p["s"]), L(f"Coupe {_fr(p['s'], 2)} s", f"Cut {_en(p['s'], 2)} s")
    if cle == "reech":
        lf, le = _hz(p["sr"])
        if p["mode"] == "conservé":
            return A.resample_keep(p["sr"]), L(f"Rééch. {lf} (conservé)", f"Resample {le} (kept)")
        return _reech_aller_retour(p["sr"]), L(f"Rééch. {lf}, aller-retour", f"Resample {le}, round trip")
    if cle == "vitesse":
        sg = "+" if p["pct"] > 0 else ""
        return _vitesse(p["pct"]), L(f"Vitesse {sg}{_fr(p['pct'], 1)} %", f"Speed {sg}{_en(p['pct'], 1)}%")
    raise Erreur(f"attaque inconnue : {cle}", f"unknown attack: {cle}")


def _passe_haut(fc):
    def f(x, sr):
        from scipy import signal
        b, a = signal.butter(6, fc / (sr / 2), "highpass")
        return signal.filtfilt(b, a, np.asarray(x, np.float64)), sr
    return f


def appliquer(fn, x, sr):
    y, sr2 = fn(np.copy(np.asarray(x, np.float64)), sr)
    y = np.asarray(y, np.float64)
    if len(y) < 2:
        raise Erreur("l'attaque ne laisse pas de son", "the attack leaves no sound")
    return y, int(sr2)


# --------------------------------------------------------------------------------------
# opérations
# --------------------------------------------------------------------------------------
def _qualite(ref, test, sr):
    from .metrics import nmr_proxy
    n = min(len(ref), len(test))
    ref, test = ref[:n], test[:n]
    e = float(np.sum((test - ref) ** 2))
    snr = 10 * math.log10(float(np.sum(ref ** 2)) / e) if e > 0 else float("inf")
    q = nmr_proxy(ref, test, sr)
    return {"snr_db": round(snr, 2), "nmr_db": round(q["nmr_tm_total_db"], 1), "rdf_pct": round(q["rdf_tm_pct"], 1)}


def _charge(texte, fmt):
    """Octets transportés pour ce texte (hexadécimal), tels que l'insertion les construit."""
    if texte is None:
        return None
    try:
        return cli.preparer_message(texte, ORIG_LEN, fmt or "auto")[0].hex()
    except ValueError:
        return None


def _cycle_s(n_octets, cle, profil):
    """Durée d'une copie complète du message (méthode optimisée), en secondes."""
    from . import improved as I
    p = cli.params(cle, profil)
    return round(I.Layout(p, n_octets).P * p.M / I.CANON_SR, 4)


def api_charge(d):
    """Octets d'un message pendant la frappe (mêmes règles que l'insertion)."""
    texte, fmt = str(d.get("texte", ""))[:400], d.get("format", "auto")
    if fmt not in ("auto", "compact", "texte"):
        raise Erreur("format inconnu", "unknown format")
    try:
        octets, compact = cli.preparer_message(texte, ORIG_LEN, fmt)
    except ValueError as e:
        raise _erreur_cli(e)
    return {"charge": octets.hex(), "format": "compact" if compact else "texte"}


def api_catalogue(_d=None):
    return {"exemples": [{k: e[k] for k in ("cle", "nom", "dossier", "duree_s", "sr", "canaux")} for e in PISTES.exemples()],
            "types": TYPES,
            "preselections": [{"cle": a[0], "libelle": a[1], "groupe": a[2], "description": a[3]} for a in PRESETS],
            "groupes": GROUPES, "groupes_types": GROUPES_TYPES, "methodes": METHODES, "profils": PROFILS,
            "max_televersement_mo": MAX_UPLOAD // 2 ** 20}


def api_charger(d):
    e = next((e for e in PISTES.exemples() if e["cle"] == d.get("exemple")), None)
    if e is None:
        raise Erreur("exemple inconnu", "unknown example")
    return charger_source(e["chemin"], os.path.basename(e["chemin"]))


def api_inserer(d):
    src = PISTES.get(d.get("source"))
    if src["role"] != "source":
        raise Erreur("choisissez d'abord un son d'origine", "choose a source sound first")
    methode = d.get("methode", "optimisee")
    if methode not in METHODES:
        raise Erreur("méthode inconnue", "unknown method")
    profil = d.get("profil", "standard")
    if profil not in PROFILS:
        raise Erreur("profil inconnu", "unknown profile")
    texte = str(d.get("texte", ""))
    cle = (d.get("cle") or "").strip() or None
    fmt = d.get("format", "auto")
    if fmt not in ("auto", "compact", "texte"):
        raise Erreur("format inconnu", "unknown format")
    t0 = time.perf_counter()
    if methode == "optimisee":
        if not texte.strip():
            raise Erreur("message vide", "empty message")
        x, sr = cli.load(src["fichier"])
        try:
            y, info = cli.inserer_signal(x, sr, texte, 80, cle, fmt, profil)
        except ValueError as e:
            raise _erreur_cli(e)
        t_ins = time.perf_counter() - t0
        ref, test = x.mean(axis=1), y.mean(axis=1)
        sortie = y
        fmt_msg = info["format"]
        info["cycle_s"] = _cycle_s(info["octets_insérés"], cle, profil)
    else:
        ref, test, sr, info = inserer_origine(src["fichier"], texte, methode)
        t_ins = time.perf_counter() - t0
        sortie = np.clip(test, -1.0, 1.0)
        info["échantillons_écrêtés"] = int(np.sum(np.abs(test) > 1.0))
        fmt_msg, cle, profil = "texte", None, None
    qual = _qualite(ref, test, sr)
    info["charge"] = _charge(texte, fmt_msg)
    st = _stem(src["nom"])
    commun = dict(nom=src["nom"], parent=src["id"], methode=methode, profil=profil, libelles=[])
    marque = PISTES.ajouter(sortie, sr, role="marque", texte=texte, cle=cle, format_msg=fmt_msg,
                            telecharger=L(f"{st}_marque_{methode}.wav", f"{st}_watermarked_{methode}.wav"), **commun)
    n = min(len(ref), len(test))
    r = test[:n] - ref[:n]
    pic = float(np.max(np.abs(r))) if n else 0.0
    gain = 0.5 / pic if pic > 0 else 1.0
    residu = PISTES.ajouter(r * gain, sr, role="residu", gain_db=round(20 * math.log10(gain), 2),
                            telecharger=L(f"{st}_filigrane_seul_{methode}.wav", f"{st}_watermark_only_{methode}.wav"),
                            **commun)
    return {"marque": marque, "residu": residu, "temps_s": round(t_ins, 3), "qualite": qual, "infos": info}


_ETAPES = OrderedDict()          # (piste, attaques…) -> signal déjà calculé : seule la fin d'une chaîne est refaite
_ETAPES_MAX = 160 * 2 ** 20      # octets gardés au plus


def _etape(a, sr):
    if not isinstance(a, dict):
        raise Erreur("attaque invalide", "invalid attack")
    if a.get("preset"):
        p = PRE.get(a["preset"])
        if p is None or p[0] == "aucune":
            raise Erreur("préréglage inconnu", "unknown preset")
        return p[4], p[1], {"preset": p[0]}
    fn, lib = construire(a.get("type"), a.get("params"), sr)
    return fn, lib, {"type": a.get("type"), "params": _valider(TYP[a["type"]], a.get("params"))}


def _entier16(y):
    """Même arrondi et même écrêtage que l'enregistrement en WAV 16 bits."""
    return np.clip(np.rint(np.asarray(y, np.float64) * 32768), -32768, 32767) / 32768


def api_oublier(d):
    """Efface les sons que la page n'utilise plus. Seule la page qui les a créés connaît leurs identifiants."""
    liste = d.get("pistes")
    if not isinstance(liste, list):
        raise Erreur("liste de pistes attendue", "a list of tracks is expected")
    connues = [p for p in liste if isinstance(p, str) and p in PISTES.items]
    for p in connues:
        PISTES.oublier(p)
    return {"effacees": len(connues)}


def api_chaine(d):
    """Applique une suite d'attaques à une piste, d'un bloc, puis extrait le message si demandé.

    garder = faux : rien n'est enregistré (recherche d'une limite)."""
    p = PISTES.get(d.get("piste"))
    if p["role"] not in ("marque", "source", "externe"):
        raise Erreur("la chaîne part d'un fichier marqué ou importé", "the chain starts from a watermarked or imported file")
    liste = d.get("attaques") or []
    if not isinstance(liste, list) or len(liste) > 12:
        raise Erreur("douze attaques au plus", "at most twelve attacks")
    x, sr = mono(p["id"])
    cle, libelles, temps, total = p["id"], [], [], 0.0
    for a in liste:
        fn, lib, norm = _etape(a, sr)
        cle += "|" + json.dumps(norm, sort_keys=True, ensure_ascii=False)
        t0 = time.perf_counter()
        v = _ETAPES.get(cle)
        if v is None:
            y, sr2 = appliquer(fn, x, sr)
            v = (_entier16(y).astype(np.float32), sr2)
            _ETAPES[cle] = v
            while len(_ETAPES) > 1 and sum(s.nbytes for s, _ in _ETAPES.values()) > _ETAPES_MAX:
                _ETAPES.popitem(last=False)
        else:
            _ETAPES.move_to_end(cle)
        x, sr = v
        libelles.append(lib)
        temps.append(round(time.perf_counter() - t0, 3))
        total += temps[-1]
    out = {"piste": None, "extraction": None, "etapes": [{"libelle": lb, "temps_s": t} for lb, t in zip(libelles, temps)],
           "temps_s": round(total, 3)}
    if d.get("garder", True) and liste:
        n = len(libelles)
        out["piste"] = PISTES.ajouter(
            x, sr, nom=p["nom"], role="attaque", parent=p["id"], methode=p.get("methode"), profil=p.get("profil"),
            texte=p.get("texte"), cle=p.get("cle"), format_msg=p.get("format_msg"), libelles=libelles,
            telecharger=L(f"{_stem(p['nom'])}_{p.get('methode') or 'son'}_attaque_{n}.wav",
                          f"{_stem(p['nom'])}_{p.get('methode') or 'sound'}_attacked_{n}.wav"))
        with _MONO_LOCK:
            _MONO[out["piste"]["id"]] = (np.ascontiguousarray(x, np.float32), int(sr))
            while len(_MONO) > 5:
                _MONO.popitem(last=False)
    e = d.get("extraire")
    if isinstance(e, dict):
        # direct : format et profil déjà connus (réglage en continu) ; même résultat, échec signalé 4 fois plus vite
        fmt, profil = (p.get("format_msg") or "auto", p.get("profil") or "auto") if e.get("direct") else ("auto", "auto")
        out["extraction"] = _extraire(x, sr, e.get("methode") or p.get("methode") or "optimisee",
                                      (e.get("cle") or "").strip() or None, fmt, profil, attendu=p.get("texte"),
                                      puces=p if e.get("puces") else None)
    return out


def _fragments(x, sr, r, cle, piste):
    """État de chaque fragment du message (murmark/puces.py), ou None si le message inséré est inconnu."""
    from . import puces
    texte, fmt, profil = piste.get("texte"), piste.get("format_msg"), piste.get("profil")
    try:
        if r["methode"] == "optimisee":
            if texte is None or piste.get("methode") != "optimisee":      # fichier externe : message relu, CRC bon
                if not r.get("trouve"):
                    return None
                texte, fmt, profil = r["message"], r["format"], r.get("profil")
            octets = cli.preparer_message(texte, ORIG_LEN, fmt or "auto")[0]
            return puces.optimisee(x, sr, octets, cli.params(cle, profil or "standard"), r.get("decalage"), r.get("recherche_synchro"))
        if texte is None or piste.get("methode") not in ("dct", "dwt_dct"):
            if r.get("crc") != "ok":
                return None
            texte = r["message"]
        return puces.origine(x, sr, texte, r["methode"], _ctx_origine().watermarker, ORIG_LEN)
    except (ValueError, IndexError):                  # son trop court pour cette méthode
        return None


def _extraire(x, sr, methode, cle=None, fmt="auto", profil="auto", attendu=None, puces=None):
    """puces : piste d'où vient le son, si l'on veut aussi l'état de chaque fragment du message."""
    t0 = time.perf_counter()
    if methode == "optimisee":
        r = cli.extraire_signal(x, sr, 80, cle, fmt, profil)
        out = {"trouve": r["trouvé"], "message": r["message"], "format": r["format"], "z_pilotes": r["z_pilotes"],
               "score_pilotes": r["score_pilotes"], "recherche_synchro": r["recherche_synchro"],
               "decalage": r["décalage_échantillons"], "profil": r["profil"], "seuil_z": SEUIL_Z,
               "charge": _charge(r["message"], r["format"]) if r["trouvé"] else None}
    elif methode in ("dct", "dwt_dct"):
        txt, crc, err = extraire_origine(np.asarray(x, np.float64), methode)
        out = {"trouve": True if crc == "ok" else (None if crc == "absent" and err is None else False),
               "message": txt, "crc": crc, "erreur": err}
    else:
        raise Erreur("méthode inconnue", "unknown method")
    out["temps_s"] = round(time.perf_counter() - t0, 3)
    out["methode"] = methode
    out["sr"] = sr
    if attendu is not None:
        out["attendu"] = attendu
        out["identique"] = bool(out["message"] is not None and out["message"].strip() == attendu.strip())
    if puces is not None:
        out["puces"] = _fragments(x, sr, out, cle, puces)
    return out


def api_extraire(d):
    p = PISTES.get(d.get("piste"))
    if p["role"] == "residu":
        raise Erreur("la piste « filigrane seul » n'est pas un son marqué",
                     "the “watermark only” track is not a watermarked sound")
    methode = d.get("methode") or p.get("methode") or "optimisee"
    cle = (d.get("cle") or "").strip() or None
    fmt = d.get("format", "auto")
    profil = d.get("profil", "auto")
    if fmt not in ("auto", "compact", "texte") or profil not in ("auto", *PROFILS):
        raise Erreur("format ou profil inconnu", "unknown format or profile")
    x, sr = mono(p["id"])
    return _extraire(x, sr, methode, cle, fmt, profil, attendu=p.get("texte"), puces=p if d.get("puces") else None)


def api_tester(d):
    """Banc d'essai : un préréglage appliqué au fichier marqué, puis extraction (rien n'est gardé)."""
    p = PISTES.get(d.get("piste"))
    if p["role"] != "marque":
        raise Erreur("le banc d'essai part d'un fichier marqué", "the benchmark starts from a watermarked file")
    a = PRE.get(d.get("attaque"))
    if a is None:
        raise Erreur("préréglage inconnu", "unknown preset")
    x, sr = mono(p["id"])
    t0 = time.perf_counter()
    y, sr2 = appliquer(a[4], x, sr)
    t_att = time.perf_counter() - t0
    out = _extraire(y, sr2, p["methode"], p.get("cle"), "auto", p.get("profil") or "auto", attendu=p["texte"])
    out["attaque"] = a[0]
    out["temps_attaque_s"] = round(t_att, 3)
    return out


def _erreur_cli(e):
    """Refus d'un message par cli.py, dans les deux langues."""
    return Erreur(str(e), getattr(e, "en", None))


ROUTES = {"/api/charger": api_charger, "/api/inserer": api_inserer, "/api/extraire": api_extraire,
          "/api/tester": api_tester, "/api/chaine": api_chaine,
          "/api/oublier": api_oublier}
SANS_VERROU = {"/api/charge": api_charge}       # réponses immédiates, sans attendre le calcul en cours


# --------------------------------------------------------------------------------------
# serveur HTTP
# --------------------------------------------------------------------------------------
def _propre(o):
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: _propre(v) for k, v in o.items() if k != "fichier"}
    if isinstance(o, (list, tuple)):
        return [_propre(v) for v in o]
    if isinstance(o, np.generic):
        return _propre(o.item())
    return o


class Serveur(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], ConnectionError):   # lecture audio interrompue par le navigateur
            return
        super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    server_version = "murmark/1"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):          # silencieux (les erreurs sont affichées à part)
        pass

    def _hote_ok(self):
        h = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
        return h in ("127.0.0.1", "localhost", "::1")

    def _envoyer(self, code, corps, ctype, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corps)

    def _json(self, obj, code=200):
        corps = obj if isinstance(obj, bytes) else json.dumps(_propre(obj), ensure_ascii=False).encode("utf-8")
        self._envoyer(code, corps, "application/json; charset=utf-8")

    def _erreur(self, code, msg, en=None):
        self._json({"erreur": msg if isinstance(msg, dict) else L(msg, en)}, code)

    def _executer(self, fn, *args, verrou=True):
        try:
            if verrou:
                with JOB:
                    res = fn(*args)
            else:
                res = fn(*args)
            self._json(res)
        except Erreur as e:
            self._erreur(400, e.texte)
        except ConnectionError:
            pass
        except Exception as e:
            traceback.print_exc()
            self._erreur(500, f"erreur interne : {type(e).__name__}: {e}", f"internal error: {type(e).__name__}: {e}")

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            if not self._hote_ok():
                return self._erreur(403, "hôte refusé", "host refused")
            u = urlparse(self.path)
            if u.path in ("/", "/index.html"):
                return self._fichier(os.path.join(WEB, "index.html"))
            if u.path.startswith("/static/"):
                nom = u.path[len("/static/"):]
                if not STATIC_RE.match(nom) or not os.path.isfile(os.path.join(WEB, nom)):
                    return self._erreur(404, "introuvable", "not found")
                return self._fichier(os.path.join(WEB, nom))
            m = re.fullmatch(r"/api/image/([0-9a-f]{32})", u.path)
            if m:
                return self._image(m.group(1), parse_qs(u.query))
            m = re.fullmatch(r"/api/vignette/(\d{1,3})\.png", u.path)
            if m:
                try:
                    return self._envoyer(200, vignette(int(m.group(1))), "image/png")
                except Erreur as e:
                    return self._erreur(404, e.texte)
            if u.path == "/favicon.ico":
                return self._fichier(os.path.join(WEB, "favicon.svg"))
            if u.path == "/api/catalogue":
                return self._executer(api_catalogue, verrou=False)
            m = re.fullmatch(r"/audio/([0-9a-f]{32})\.wav", u.path)
            if m:
                q = parse_qs(u.query)
                return self._audio(m.group(1), "dl" in q, (q.get("lang") or ["en"])[0])
            return self._erreur(404, "introuvable", "not found")
        except ConnectionError:
            pass

    def _fichier(self, path):
        with open(path, "rb") as f:
            corps = f.read()
        self._envoyer(200, corps, CTYPES.get(os.path.splitext(path)[1].lower(), "application/octet-stream"),
                      {"Content-Security-Policy": CSP})

    def _image(self, pid, q):
        try:
            num = lambda k, f=float: f(q[k][0]) if k in q else None   # noqa: E731
            meta, corps = image(pid, num("t0"), num("t1"), num("cols", int) or 1400, num("rows", int) or 256)
            self._envoyer(200, corps, "application/octet-stream", {"X-Image": json.dumps(_propre(meta))})
        except Erreur as e:
            self._erreur(404, e.texte)
        except (ValueError, KeyError):
            self._erreur(400, "paramètres invalides", "invalid parameters")

    def _audio(self, pid, telechargement, lang="en"):
        try:
            meta = PISTES.get(pid)
        except Erreur as e:
            return self._erreur(404, e.texte)
        path = PISTES.chemin(pid)
        size = os.path.getsize(path)
        start, end, code = 0, size - 1, 200
        rg = self.headers.get("Range")
        if rg:
            m = re.fullmatch(r"\s*bytes=(\d*)-(\d*)\s*", rg)
            if m and (m.group(1) or m.group(2)):
                if m.group(1):
                    start = int(m.group(1))
                    end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
                else:
                    start = max(0, size - int(m.group(2)))
                if start > end or start >= size:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                code = 206
        self.send_response(code)
        self.send_header("Content-Type", "audio/wav")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Cache-Control", "no-store")
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if telechargement:
            nom = _tr(meta.get("telecharger"), lang) or (pid + ".wav")
            self.send_header("Content-Disposition",
                             f"attachment; filename=\"{_stem(nom)}.wav\"; filename*=UTF-8''{quote(nom)}")
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(path, "rb") as f:
            f.seek(start)
            reste = end - start + 1
            while reste > 0:
                bloc = f.read(min(1 << 20, reste))
                if not bloc:
                    break
                self.wfile.write(bloc)
                reste -= len(bloc)

    def do_POST(self):
        try:
            if not self._hote_ok():
                return self._erreur(403, "hôte refusé", "host refused")
            if self.headers.get("X-WM") != "1":            # empêche les requêtes venues d'autres sites
                return self._erreur(403, "requête refusée", "request refused")
            u = urlparse(self.path)
            n = int(self.headers.get("Content-Length") or 0)
            if u.path == "/api/televerser":
                return self._televerser(u, n)
            if n > 1_000_000:
                return self._erreur(413, "requête trop grande", "request too large")
            try:
                d = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return self._erreur(400, "JSON invalide", "invalid JSON")
            fn = ROUTES.get(u.path)
            d = d if isinstance(d, dict) else {}
            if u.path in SANS_VERROU:
                return self._executer(SANS_VERROU[u.path], d, verrou=False)
            if fn is None:
                return self._erreur(404, "introuvable", "not found")
            return self._executer(fn, d)
        except ConnectionError:
            pass

    def _televerser(self, u, n):
        q = parse_qs(u.query)
        nom = os.path.basename(q.get("nom", ["fichier"])[0])[:200] or "fichier"
        role = "externe" if q.get("role", [""])[0] == "externe" else "source"
        ext = os.path.splitext(nom)[1].lower()
        if n <= 0 or n > MAX_UPLOAD:
            self.close_connection = True                 # corps non lu : on ferme la connexion
            return self._erreur(413, f"fichier vide ou trop gros (maximum {MAX_UPLOAD // 2**20} Mo)",
                                f"empty or too large file (maximum {MAX_UPLOAD // 2**20} MB)")
        if ext not in AUDIO_EXT:
            self.rfile.read(n)
            return self._erreur(400, f"format non pris en charge ({ext or 'sans extension'}) : {', '.join(AUDIO_EXT)}",
                                f"unsupported format ({ext or 'no extension'}): {', '.join(AUDIO_EXT)}")
        path = os.path.join(PISTES.dir, "src_" + uuid.uuid4().hex + ext)
        with open(path, "wb") as f:
            reste = n
            while reste > 0:
                bloc = self.rfile.read(min(1 << 20, reste))
                if not bloc:
                    break
                f.write(bloc)
                reste -= len(bloc)
        return self._executer(charger_source, path, nom, role)


def _prechauffer():
    """Prépare ce qui ralentirait le premier usage : sons d'exemple, librosa, code d'origine, vignettes."""
    PISTES.exemples()
    with contextlib.suppress(Exception):
        import librosa
        librosa.resample(np.zeros(4096, np.float32), orig_sr=44100, target_sr=22050)
        _ctx_origine()
    for i in range(len(PISTES.exemples())):
        with contextlib.suppress(Exception):
            vignette(i)


def main(argv=None):
    global PISTES
    ap = argparse.ArgumentParser(prog="python -m murmark",
                                 description="Murmark: test bench for audio watermarks, in the browser.",
                                 epilog='Command line instead: python -m murmark embed IN OUT --text "..." '
                                        "or python -m murmark extract FILE (add --help for the options).")
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--no-browser", "--sans-navigateur", dest="sans_navigateur", action="store_true",
                    help="do not open the browser")
    ap.add_argument("--lang", choices=["en", "fr"], default=None, help="page language, English by default")
    a = ap.parse_args(argv)
    fr = a.lang == "fr"
    for flux in (sys.stdout, sys.stderr):          # console Windows : pas de plantage sur un caractère rare
        with contextlib.suppress(Exception):
            flux.reconfigure(errors="replace")
    for outil in ("ffmpeg", "ffprobe"):
        if shutil.which(outil) is None:
            print(f"{outil} est introuvable : installez ffmpeg et ajoutez-le au PATH." if fr else
                  f"{outil} not found: install ffmpeg and add it to the PATH.", file=sys.stderr)
            return 1
    try:
        srv = Serveur(("127.0.0.1", a.port), Handler)
    except OSError:
        print(f"Le port {a.port} est déjà utilisé (interface déjà lancée ?). "
              f"Ouvrez http://127.0.0.1:{a.port}/ ou relancez avec --port {a.port + 1}" if fr else
              f"Port {a.port} is already in use (is the interface already running?). "
              f"Open http://127.0.0.1:{a.port}/ or restart with --port {a.port + 1}", file=sys.stderr)
        return 1
    PISTES = Pistes()
    threading.Thread(target=effacer_anciens, daemon=True).start()
    threading.Thread(target=_prechauffer, daemon=True).start()
    url = f"http://127.0.0.1:{a.port}/" + (f"?lang={a.lang}" if a.lang else "")
    print(f"Murmark : {url}\nArrêt : Ctrl+C dans ce terminal." if fr else
          f"Murmark: {url}\nStop: Ctrl+C in this terminal.", flush=True)
    if not a.sans_navigateur:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
        shutil.rmtree(PISTES.dir, ignore_errors=True)
        print("Arrêté, fichiers temporaires effacés." if fr else "Stopped, temporary files deleted.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
