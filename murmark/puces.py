"""Fragments du message relus un par un, pour la bande « Message » de l'interface.

Le message n'est pas écrit à un endroit du son : il est découpé en milliers de petites pièces (« puces »),
chacune placée dans une tranche de temps et une tranche de fréquence. Quand on connaît le message inséré, on peut
dire de chacune si elle est relue juste ou fausse, donc montrer OÙ une attaque abîme le message, et pas seulement
s'il est perdu. Rien ici ne participe à la lecture : c'est un constat fait après coup, avec les fonctions de
murmark/improved.py (méthode optimisée) et le code du rapport (DCT, DWT+DCT), sans les modifier.

Valeur envoyée pour une puce : son signe dit si elle est relue juste (+) ou à l'envers (-), sa grandeur (64 à 127)
avec quelle assurance ; -128 : rien à cet endroit.
"""
from __future__ import annotations

import base64
import functools

import numpy as np

from . import ecc
from . import improved as I

VIDE = -128
COLS_MAX = 6000


def _paquet(z, debut_s, pas_s, bords_hz, **autres):
    """z : (colonnes, rangs du grave à l'aigu), nan si vide -> réponse JSON, rang 0 = aigu."""
    juste = z > 0
    plein = np.isfinite(z)
    n = int(plein.sum())
    pct = round(100.0 * float(juste[plein].mean()), 1) if n else None
    z = np.where(juste, 0.5 + 0.5 * z, np.where(plein, 0.5 * z - 0.5, np.nan))
    par = 1 + (len(z) - 1) // COLS_MAX if len(z) else 1            # son très long : colonnes regroupées
    if par > 1:
        c = int(np.ceil(len(z) / par))
        w = np.full((c * par, z.shape[1]), np.nan)
        w[: len(z)] = z
        w = w.reshape(c, par, -1)
        k = np.isfinite(w).sum(axis=1)
        z = np.where(k > 0, np.nansum(w, axis=1) / np.maximum(k, 1), np.nan)
    q = np.full(z.shape, VIDE, np.int8)
    ok = np.isfinite(z)
    q[ok] = np.rint(127 * np.clip(z[ok], -1, 1)).astype(np.int8)
    return {"b64": base64.b64encode(q.T[::-1].tobytes()).decode("ascii"), "cols": int(q.shape[0]), "rangs": int(q.shape[1]),
            "debut_s": round(float(debut_s), 6), "pas_s": float(pas_s * par), "bords_hz": [round(float(b), 1) for b in bords_hz],
            "justes_pct": pct, "nombre": n, **autres}


# --------------------------------------------------------------------------------------
# méthode optimisée
# --------------------------------------------------------------------------------------
def optimisee(x, sr, octets, p, decalage=0, cherche=False):
    """octets : message inséré ; p : paramètres (clé, profil) ; decalage : début de grille trouvé à la lecture.

    Après une recherche de synchronisation ratée, la grille annoncée peut être un hasard : on garde celle,
    d'origine ou trouvée, où le message connu se relit le mieux."""
    lay = I.Layout(p, len(octets))
    code = I._fec_encode(p, ecc.bytes_to_bits(ecc.add_crc(octets)))
    y = I._to_canon(x, sr)
    if len(y) < 4 * p.M:
        return None
    meilleur = None
    for tau in dict.fromkeys([0, int(decalage or 0)] if cherche else [0]):
        C, _ = I.analyze(y[tau:], p.M)
        fr = np.arange(1, C.shape[0] - 1)
        V, _ = I._groups(C[fr], lay)
        m, sig = I._soft_from_groups(V, lay, p)
        phase = 0
        if cherche:                                   # phase du cycle : corrélation des puces pilotes repliées
            r = np.zeros((lay.P, lay.S))
            np.add.at(r, fr % lay.P, m[:, lay.sync_groups])
            s = 1.0 - 2.0 * lay.sync_bits
            phase = int(np.argmax([float((r * np.roll(s, -j, axis=0)).sum()) for j in range(lay.P)]))
        for j in dict.fromkeys([0, phase]):
            z = m * (1.0 - 2.0 * lay.chip_bits(code, (fr + j) % lay.P))
            note = float(z.mean())
            if meilleur is None or note > meilleur[0]:
                meilleur = (note, np.where(sig >= p.min_sigma, z, np.nan), tau, j)
    _, z, tau, phase = meilleur
    tour = (np.arange(1, len(z) + 1) + phase) // lay.P                 # numéro de la copie du message, trame par trame
    copies = [[int(n), round(100.0 * float((z[tour == n] > 0).sum()) / max(1, int(np.isfinite(z[tour == n]).sum())), 1)] for n in np.unique(tour)]
    df = I.CANON_SR / (2 * p.M)
    pas = p.M / I.CANON_SR
    return _paquet(z, (tau + 0.5 * p.M) / I.CANON_SR, pas, [(lay.k_lo + g * p.L) * df for g in range(lay.G + 1)],
                   pilotes=[int(lay.G - 1 - g) for g in lay.sync_groups], cycle_s=round(lay.P * pas, 4),
                   phase_s=round((tau - (phase + 0.5) * p.M) / I.CANON_SR, 4), copies=copies)   # phase_s : début de la copie 0


# --------------------------------------------------------------------------------------
# méthodes du rapport
# --------------------------------------------------------------------------------------
@functools.lru_cache(maxsize=8)
def _positions(n_seg, n_bits, graine, n_coeffs, bas, haut, ajout):
    """Segment de chaque bit et ses coefficients (triés), tirés comme dans rapport6.py."""
    etat = np.random.RandomState(graine)              # même suite que np.random.seed(graine) puis np.random.choice
    seg = etat.choice(np.arange(n_seg), size=n_bits, replace=False)
    k = np.stack([np.sort(np.random.RandomState(i + graine + ajout).choice(np.arange(bas, haut), size=n_coeffs, replace=False))
                  for i in range(n_bits)])
    return seg, k


def origine(x, sr, texte, methode, w, longueur=80):
    """w : AudioWatermarker du rapport. Un rang par coefficient porteur, du plus grave au plus aigu."""
    from scipy.fft import dct
    octets = texte.ljust(longueur)[:longueur].encode("utf-8")
    bits = lambda o: [(b >> i) & 1 for b in o for i in range(7, -1, -1)]
    import zlib
    code = w.hamming_encode_bitstring(bits(octets + zlib.crc32(octets).to_bytes(4, "big")))
    L = w.segment_length
    copies = (len(x) // L) // len(code)
    if copies < 1:                                    # son court : bits directs, segments plus courts
        code = bits(octets)
        L = w._auto_segment_length(len(x), len(code))
        copies = 1
    n_seg, attendu = len(x) // L, np.array(code * copies)
    if n_seg < len(attendu):
        return None
    dwt = methode == "dwt_dct"
    taille = L // 2 if dwt else L                     # Haar, niveau 1 : la moitié basse, un échantillon sur deux
    bas, haut = int(taille * w.band_lower_pct / 100), int(taille * w.band_upper_pct / 100)
    seg, k = _positions(n_seg, len(attendu), w.seed, w.n_coeffs, bas, haut, 123 if dwt else 0)
    blocs = np.asarray(x[: n_seg * L], dtype=np.float64).reshape(n_seg, L)[seg]
    if dwt:
        blocs = (blocs[:, 0::2] + blocs[:, 1::2]) / np.sqrt(2.0)
    c = np.take_along_axis(dct(blocs, norm="ortho", axis=1), k, axis=1)
    z = np.full((n_seg, w.n_coeffs), np.nan)
    z[seg] = np.where(c >= 0, 1.0, -1.0) * (2.0 * attendu[:, None] - 1.0)
    pas_hz = sr / (2.0 * L)
    return _paquet(z, 0.0, L / sr, [(bas + (haut - bas) * i / w.n_coeffs) * pas_hz for i in range(w.n_coeffs + 1)],
                   pilotes=[], cycle_s=None, phase_s=0.0, copies=[])
