"""Méthode OPTIMISÉE : STDM perceptuel en MDCT + turbo-code + synchronisation par pilotes.

Ce qui change par rapport à la DCT d'origine, et pourquoi (chaque point corrige une
faiblesse observée dans le rapport ou dans le code) :

1. Transformée : MDCT orthogonale à recouvrement (fenêtre sinus, 2048/1024) au lieu de la DCT
   par blocs disjoints -> pas de discontinuité aux frontières de blocs, et l'analyse retrouve
   exactement les coefficients modifiés.
2. Bande en Hz absolus (600-4200 Hz), choisie par mesure (run_004_band_fidelity) au lieu de
   33-66 % de Nyquist (7,3-14,5 kHz) : zone qui survit au MP3/AAC/Opus, au rééchantillonnage
   (fs/2) et au passe-haut 500 Hz.
3. Porteur : STDM (« spread-transform dither modulation ») au lieu de « coefficient += alpha ;
   décision = signe » ; chaque bit est étalé sur L=14 coefficients. Pas Delta = beta * sigma_perp
   mesuré hors de la direction de projection (invariant à l'insertion et au gain) : le filigrane
   suit le niveau local du signal, rien n'est ajouté dans les silences.
4. Compensation de distorsion de Costa (dc_alpha 0,5, beta 1,6) : même distorsion que la QIM
   pure de pas moitié, bien plus robuste aux attaques fortes (run_012).
5. Garde de débordement temporel (decay_db 6) : pas d'insertion dans les trames où le
   filigrane s'étalerait sur un passage nettement plus calme (pré/post-écho, parole).
6. Code correcteur : turbo-code R=1/5 (2 codeurs récursifs à 8 états, murmark/turbo.py) + CRC-32,
   au lieu de Hamming(7,4) + vote majoritaire. Décodage souple itératif, arrêt dès que le CRC
   est bon. Pondération des puces par fiabilité (classe de niveau x groupe), initialisée sur
   les pilotes puis affinée par décision (run_018 à run_020).
7. Synchronisation : groupes pilotes ; si la grille d'origine échoue (rognage, délai codec),
   recherche du décalage et de la phase du cycle par corrélation FFT des seules raies pilotes
   (13 fois plus rapide que des MDCT complètes, mêmes candidats). Porte de détection : pas de
   décodage tant que les pilotes ne dépassent pas 4 écarts-types (vitesse, faux positifs).
8. Clé secrète (SHA-256) pour toutes les séquences pseudo-aléatoires ; bits codés brouillés.
9. Message : texte brut ou, pour le format du rapport A/D/H, codage compact SANS PERTE sur
   48 octets au lieu de 80 (murmark/payload.py), nettement plus robuste.

Configurations : BEST (livrée), ROBUST (+3 dB de distorsion), et les étapes précédentes
(V1, V2, BEST_V1, BEST_CONV, ROBUST_CONV) conservées pour reproduire les campagnes passées.
"""
from __future__ import annotations

import functools
import hashlib
from dataclasses import dataclass, replace

import numpy as np
from scipy.ndimage import convolve1d

from . import ecc, turbo
from .mdct import analyze, synthesize, frame_signal, mdct_frames

CANON_SR = 44100


@dataclass(frozen=True)
class Params:
    M: int = 1024              # pas MDCT (fenêtre 2M) à 44,1 kHz : 23,2 ms
    f_lo: float = 600.0        # Hz
    f_hi: float = 4200.0       # Hz
    L: int = 14                # coefficients par puce
    sync_hz: tuple = (1000.0, 1800.0)  # v1 : groupes pilotes par fréquence ; v2 : len() = nb de pilotes
    beta: float = 0.6          # Delta = beta * sigma_perp
    dc_alpha: float = 1.0      # compensation de distorsion (1 = STDM pur)
    key: str = "murmark"       # clé par défaut, publique : en choisir une autre pour un usage réel
    min_sigma: float = 1e-6    # groupe quasi muet : pas d'insertion / poids nul
    dd_iters: int = 2          # passes de pondération dirigées par la décision
    dd_classes: int = 5        # classes de niveau (quantiles) par groupe pour la fiabilité
    whiten: bool = False       # v2 : blanchiment par enveloppe spectrale
    env_hw: int = 8            # v2 : demi-largeur du lissage d'enveloppe (en raies, ±172 Hz)
    interleave: bool = False   # v2 : groupes entrelacés sur toute la bande
    embed_iters: int = 1       # v2 : itérations d'auto-cohérence (enveloppe recalculée)
    transient_db: float = 0.0  # v2 : > 0 active la garde anti pré-écho (seuil en dB)
    decay_db: float = 0.0      # > 0 : pas d'insertion dans les trames à chute d'énergie > decay_db
    psy: bool = False          # v3 : déplacement QIM borné par le seuil de masquage (murmark/psycho.py)
    psy_margin_db: float = 0.0 # v3 : marge sous le seuil (dB, négatif = plus discret)
    psy_p: float = 2.0         # v3 : moyenne d'ordre p du NMR par raie dans une puce (inf = max)
    fec: str = "conv"          # code correcteur : "conv" (K=7, R=1/3), "turbo3" (R=1/3), "turbo5" (R=1/5)
    turbo_iters: int = 8       # itérations max du décodeur turbo (arrêt anticipé par le CRC)
    pilot_init: bool = False   # passe 0 pondérée par classe de niveau, estimée sur les pilotes
    sync_fast: bool = False    # recherche de synchro par corrélation FFT des seules raies pilotes
    pilot_gate: float = 0.0    # > 0 : pas de décodage si le score pilote est < pilot_gate écarts-types


V1 = Params()
V2 = Params(whiten=True, interleave=True, embed_iters=2, transient_db=15.0, L=28, beta=0.9,
            sync_hz=(0.0,))
# 1re configuration retenue (run_010_tune_dev) : V1 + beta 0,8 + garde temporelle 6 dB.
# Évaluée sur le corpus (run_011, arrêtée) : échecs au bruit sigma=0,005 sur la parole calme.
BEST_V1 = Params(beta=0.8, decay_db=6.0)
# 2e configuration (run_012_tune_dev, attaques de bruit relatif sur les fichiers de dev) :
# compensation de distorsion de Costa (SCS) : pas Delta doublé (beta 1,6) et déplacement moitié
# (dc_alpha 0,5) -> MÊME loi de déplacement, donc même distorsion, mais bien plus robuste aux
# attaques fortes (bruit, codecs 64k). Code convolutif. Évaluée sur le corpus : run_013.
BEST_CONV = Params(beta=1.6, dc_alpha=0.5, decay_db=6.0)
ROBUST_CONV = Params(beta=2.263, dc_alpha=0.5, decay_db=6.0)
# Configuration RETENUE (run_018_fec_dev + diagnostic de pondération) : même insertion que
# BEST_CONV (même distorsion), mais turbo-code R=1/5 et passe 0 pondérée par les pilotes.
BEST = replace(BEST_CONV, fec="turbo5", pilot_init=True, sync_fast=True, pilot_gate=4.0)
# Mode « robuste » (+3 dB de distorsion) pour les usages exposés à un bruit fort.
ROBUST = replace(ROBUST_CONV, fec="turbo5", pilot_init=True, sync_fast=True, pilot_gate=4.0)


def _fec_npar(p):
    return {"turbo3": 1, "turbo5": 2}[p.fec]


def _fec_len(p, n_info):
    return ecc.coded_length(n_info) if p.fec == "conv" else turbo.coded_length(n_info, _fec_npar(p))


def _fec_encode(p, info_bits):
    return ecc.conv_encode(info_bits) if p.fec == "conv" else turbo.encode(info_bits, _fec_npar(p))


def _fec_decode(p, soft, n_info):
    """Retourne (bits d'information, crc_ok, message)."""
    if p.fec == "conv":
        bits, _ = ecc.viterbi_decode(soft, n_info)
        ok, msg = ecc.check_crc(ecc.bits_to_bytes(bits))
        return bits, ok, msg
    chk = lambda b: ecc.check_crc(ecc.bits_to_bytes(b))[0]
    bits, ok, _ = turbo.decode(soft, n_info, _fec_npar(p), iters=p.turbo_iters, check=chk)
    ok2, msg = ecc.check_crc(ecc.bits_to_bytes(bits))
    return bits, bool(ok and ok2), msg


def _rng(key: str, label: str):
    h = hashlib.sha256((key + "|" + label).encode()).digest()
    return np.random.default_rng(int.from_bytes(h[:8], "big"))


class Layout:
    """Toute la géométrie dérivée de (Params, longueur du message)."""

    def __init__(self, p: Params, n_payload_bytes: int):
        self.p = p
        df = CANON_SR / (2 * p.M)
        k_lo = int(np.ceil(p.f_lo / df))
        k_hi = int(np.floor(p.f_hi / df))
        G = (k_hi - k_lo) // p.L
        self.G = G
        self.k_lo, self.nb = k_lo, G * p.L
        if p.interleave:
            pos = _rng(p.key, "interleave").permutation(self.nb).reshape(G, p.L)
            pos.sort(axis=1)
        else:
            pos = np.arange(self.nb).reshape(G, p.L)
        self.pos = pos                                   # positions dans la bande
        self.bins = k_lo + pos                           # raies MDCT
        hw = p.env_hw if p.whiten else 0
        self.ext_lo = max(0, k_lo - hw)
        self.ext_hi = min(p.M, k_lo + self.nb + hw)
        self.band_off = k_lo - self.ext_lo               # début de la bande dans la zone étendue
        centers = (self.bins.mean(axis=1) + 0.5) * df
        if p.interleave:
            sync = list(range(len(p.sync_hz)))
        else:
            sync = sorted({int(np.argmin(np.abs(centers - f))) for f in p.sync_hz})
        self.sync_groups = np.array(sync, dtype=np.int64)
        self.pay_groups = np.array([g for g in range(G) if g not in sync], dtype=np.int64)
        self.S, self.H = len(self.sync_groups), len(self.pay_groups)
        self.n_info = (n_payload_bytes + 4) * 8          # + CRC-32
        self.n_coded = _fec_len(p, self.n_info)
        self.P = int(np.ceil(self.n_coded / self.H))      # trames par cycle
        r = _rng(p.key, "signs")
        self.U = r.choice([-1.0, 1.0], size=(G, p.L)) / np.sqrt(p.L)
        self.delta = _rng(p.key, "dither").random(G)      # dither en fraction de Delta
        self.sync_bits = _rng(p.key, "sync").integers(0, 2, size=(self.P, self.S)).astype(np.uint8)
        nslots = self.P * self.H
        perm = _rng(p.key, "perm").permutation(nslots)
        self.slot_bit = (perm % self.n_coded).reshape(self.P, self.H)   # bit codé porté
        self.slot_pn = _rng(p.key, "pn").integers(0, 2, size=(self.P, self.H)).astype(np.uint8)
        self.centers_hz = centers
        self.env_kernel = np.hanning(2 * hw + 3)[1:-1] if hw > 0 else None

    def chip_bits(self, coded, phases):
        """Bits à insérer (F, G) pour les phases de cycle données (F,)."""
        F = len(phases)
        B = np.zeros((F, self.G), dtype=np.uint8)
        B[:, self.sync_groups] = self.sync_bits[phases]
        B[:, self.pay_groups] = coded[self.slot_bit[phases]] ^ self.slot_pn[phases]
        return B


# --------------------------------------------------------------------------------------
# outils
# --------------------------------------------------------------------------------------
def _resample(x, sr_from, sr_to):
    if sr_from == sr_to:
        return np.asarray(x, dtype=np.float64)
    import soxr
    return soxr.resample(np.asarray(x, dtype=np.float64), sr_from, sr_to, quality="VHQ")


def _group_stats(V, U):
    """V : (..., G, L) ; retourne projection x et sigma_perp (..., G)."""
    x = np.einsum("...gl,gl->...g", V, U)
    e = np.einsum("...gl,...gl->...g", V, V)
    sig = np.sqrt(np.maximum(e - x * x, 0.0) / (V.shape[-1] - 1))
    return x, sig


def _band_and_env(Cf, lay):
    """Cf : (..., M) coefficients de trames. Retourne (bande (..., nb), enveloppe (..., nb))."""
    ext = Cf[..., lay.ext_lo: lay.ext_hi]
    band = ext[..., lay.band_off: lay.band_off + lay.nb]
    if lay.env_kernel is None:
        return band, None
    k = lay.env_kernel
    e2 = convolve1d(ext * ext, k / k.sum(), axis=-1, mode="nearest")
    env = np.sqrt(e2[..., lay.band_off: lay.band_off + lay.nb])
    floor = 1e-7
    return band, np.maximum(env, floor)


def _groups(Cf, lay):
    """Tenseur des puces (..., G, L) dans le domaine (éventuellement blanchi)."""
    band, env = _band_and_env(Cf, lay)
    w = band if env is None else band / env
    return w[..., lay.pos], env


def _transient_mask(x, n_frames, M, thr_db, decay_db=0.0):
    """True pour les trames (indices 0..n_frames-1 de analyze) où l'insertion est permise.

    thr_db > 0 : garde anti pré-écho d'origine (attaque forte précédée d'un passage calme).
    decay_db > 0 : garde de DÉBORDEMENT TEMPOREL : le filigrane d'une trame suit la fenêtre
    sinus sur 46 ms avec une puissance proportionnelle à l'énergie moyenne (pondérée) de la
    fenêtre ; on refuse la trame si, dans un sous-bloc de 2,9 ms, cette puissance dépasse de
    plus de decay_db dB l'énergie locale du signal, après masquage temporel simple
    (postérieur : -1,5 dB par sous-bloc ; antérieur : -10 dB par sous-bloc)."""
    keep = np.ones(n_frames, dtype=bool)
    if thr_db <= 0 and decay_db <= 0:
        return keep
    sub = M // 8                                    # 16 sous-blocs par fenêtre de 2M (pas = 8)
    pad = np.zeros(M + len(x) + 3 * M)
    pad[M: M + len(x)] = x
    nsub = len(pad) // sub
    E = (pad[: nsub * sub].reshape(nsub, sub) ** 2).mean(axis=1) + 1e-12
    if thr_db > 0:
        for f in range(n_frames):
            e = E[f * 8: f * 8 + 16]
            if len(e) < 16:
                break
            i = int(np.argmax(e))
            if i > 0 and 10 * np.log10(e[i] / e[:i].mean()) > thr_db:
                keep[f] = False
    if decay_db > 0:
        Em = E.copy()
        fwd, bwd = 10 ** -0.15, 10 ** -1.0
        for j in range(1, nsub):                    # masquage postérieur
            Em[j] = max(Em[j], Em[j - 1] * fwd)
        for j in range(nsub - 2, -1, -1):           # masquage antérieur (court)
            Em[j] = max(Em[j], Em[j + 1] * bwd)
        n = np.arange(2 * M)
        w2 = (np.sin(np.pi * (n + 0.5) / (2 * M)) ** 2).reshape(16, sub).mean(axis=1)
        nf = min(n_frames, (nsub - 16) // 8 + 1)
        idx = np.arange(nf)[:, None] * 8 + np.arange(16)[None, :]
        e, em = E[idx], Em[idx]
        ebar = (e * w2).sum(axis=1, keepdims=True) / w2.sum()
        ratio_db = 10 * np.log10((w2[None, :] * ebar) / em).max(axis=1)
        keep[:nf] &= ratio_db <= decay_db
    return keep


# --------------------------------------------------------------------------------------
# insertion
# --------------------------------------------------------------------------------------
def embed(audio, sr, payload: bytes, p: Params = BEST):
    """Retourne (audio_marqué float32 à la fréquence d'origine, infos)."""
    lay = Layout(p, len(payload))
    info_bits = ecc.bytes_to_bits(ecc.add_crc(payload))
    coded = _fec_encode(p, info_bits)
    x0 = np.asarray(audio, dtype=np.float64)
    x = _resample(x0, sr, CANON_SR)
    C, n = analyze(x, p.M)
    F = C.shape[0]
    fr = np.arange(1, F - 1)                     # trames entièrement dans le signal
    B = lay.chip_bits(coded, fr % lay.P).astype(np.float64)
    off = lay.delta[None, :] + B / 2.0
    keep = _transient_mask(x, F, p.M, p.transient_db, p.decay_db)[fr]
    flat_idx = lay.pos.reshape(-1)
    Cw = C[fr].copy()                            # trames utiles (F', M)
    A = None
    if p.psy:                                    # puissance de modification admissible par raie
        from .psycho import model as _psy
        A = _psy(p.M).allowed_mdct_power(x, fr, lay.k_lo + np.arange(lay.nb))[:, lay.pos]   # (F', G, L)
        A = np.maximum(A, 1e-30)
        g = 10 ** (p.psy_margin_db / 10)
    clipped = 0.0
    for it in range(max(1, p.embed_iters)):
        V, env = _groups(Cw, lay)                # (F', G, L)
        xp, sig = _group_stats(V, lay.U)
        Delta = p.beta * sig
        safe = np.where(Delta > 0, Delta, 1.0)
        q = (np.round(xp / safe - off) + off) * safe
        d = (p.dc_alpha if it == 0 else 1.0) * (q - xp)
        if it > 0 and p.dc_alpha != 1.0:
            break                                # la compensation de distorsion n'est pas itérée
        if A is not None:
            # changement par raie = d * U_k (* env_k si blanchi) ; NMR_k = (d U_k env_k)^2 / A_k
            c = lay.U[None] ** 2 if env is None else lay.U[None] ** 2 * env[:, lay.pos] ** 2
            w = c / A
            agg = np.max(w, axis=-1) if np.isinf(p.psy_p) else np.mean(w ** p.psy_p, axis=-1) ** (1.0 / p.psy_p)
            bmax = np.sqrt(g / np.maximum(agg, 1e-300))
            clipped = float(np.mean(np.abs(d) > bmax))
            d = np.clip(d, -bmax, bmax)
        d[sig < p.min_sigma] = 0.0
        d[~keep] = 0.0
        V2_ = V + d[..., None] * lay.U[None]
        band, _ = _band_and_env(Cw, lay)
        newband = band.copy()
        if env is None:
            newband[:, flat_idx] = V2_.reshape(len(fr), -1)
        else:
            newband[:, flat_idx] = V2_.reshape(len(fr), -1) * env[:, flat_idx]
        Cw[:, lay.k_lo: lay.k_lo + lay.nb] = newband
    C2 = C.copy()
    C2[fr] = Cw
    y = synthesize(C2, p.M, n)
    resid = y - x
    if sr != CANON_SR:
        resid = _resample(resid, CANON_SR, sr)
        if len(resid) != len(x0):
            resid = np.resize(resid, len(x0))
    out = np.clip(x0 + resid, -1.0, 1.0).astype(np.float32)
    infos = {"frames": int(F), "cycle_frames": int(lay.P), "groups": int(lay.G),
             "chips_per_s": float(lay.G * CANON_SR / p.M), "repetitions": float(len(fr) / lay.P),
             "embedded_fraction": float(np.mean((sig >= p.min_sigma) & keep[:, None])),
             "transient_skipped_frames": int((~keep).sum()), "psy_clipped_fraction": clipped}
    return out, infos


# --------------------------------------------------------------------------------------
# extraction
# --------------------------------------------------------------------------------------
def _soft_from_groups(V, lay, p, groups=None):
    U = lay.U if groups is None else lay.U[groups]
    dl = lay.delta if groups is None else lay.delta[groups]
    xp, sig = _group_stats(V, U)
    ok = sig >= p.min_sigma
    theta = 2 * np.pi * (xp / np.where(ok, p.beta * sig, 1.0) - dl)
    return np.where(ok, np.cos(theta), 0.0), sig


def _accumulate(m_pay, w_pay, phases, lay):
    mp = m_pay * w_pay * (1.0 - 2.0 * lay.slot_pn[phases])
    acc = np.zeros(lay.n_coded)
    np.add.at(acc, lay.slot_bit[phases].reshape(-1), mp.reshape(-1))
    return acc


def _decode_from_C(C, frame_ids, phases, lay, p, dd_iters=None, return_acc=False):
    """Décodage souple. Passe 0 : poids uniformes. Si le CRC échoue, passes « dirigées par
    la décision » : on ré-encode le message décodé, on estime la fiabilité moyenne/variance
    des puces par (groupe x classe de niveau) avec les pilotes + les puces re-prédites,
    puis on pondère chaque puce par mu/var (combinaison quasi optimale)."""
    dd_iters = p.dd_iters if dd_iters is None else dd_iters
    V, _ = _groups(C[frame_ids], lay)
    m, sig = _soft_from_groups(V, lay, p)
    if p.whiten:      # niveau réel du groupe (sigma en domaine blanchi ~ 1) pour les classes
        band, _ = _band_and_env(C[frame_ids], lay)
        lvl = np.sqrt(np.mean(band[..., lay.pos] ** 2, axis=-1))
    else:
        lvl = sig
    valid = sig >= p.min_sigma
    pil_sign = 1.0 - 2.0 * lay.sync_bits[phases]
    ms = m[:, lay.sync_groups] * pil_sign
    vs = valid[:, lay.sync_groups]
    pilot_score = float(ms[vs].mean()) if vs.any() else 0.0
    # sous l'hypothèse « pas de filigrane aligné », cos(theta) est ~uniforme : écart-type 1/sqrt(2)
    pilot_z = pilot_score * np.sqrt(max(int(vs.sum()), 1)) / np.sqrt(0.5)
    if p.pilot_gate > 0 and pilot_z < p.pilot_gate:
        return False, b"", {"pilot_score": pilot_score, "pilot_z": float(pilot_z), "codeword_agreement": 0.0,
                            "soft_corr": 0.0, "dd_passes": -1, "bits": None, "gated": True}
    w = valid.astype(np.float64)
    ls = np.log(np.maximum(lvl, 1e-12))
    qs = np.arange(1, p.dd_classes) / p.dd_classes   # = [0.2, 0.4, 0.6, 0.8] exactement pour 5
    edges = np.quantile(ls[valid], qs) if valid.sum() > 200 else np.array([])
    cls = np.digitize(ls, edges)
    ncls = len(edges) + 1
    if p.pilot_init:                     # fiabilité par classe de niveau mesurée sur les pilotes
        cs = cls[:, lay.sync_groups]
        w = np.zeros_like(m)
        for c in range(ncls):
            sel = vs & (cs == c)
            if sel.sum() >= 20:
                w[valid & (cls == c)] = max(ms[sel].mean(), 0.0) / max(ms[sel].var(), 0.05)
        if not np.any(w):
            w = valid.astype(np.float64)
    for it in range(dd_iters + 1):
        acc = _accumulate(m[:, lay.pay_groups], w[:, lay.pay_groups], phases, lay)
        bits, ok, msg = _fec_decode(p, acc, lay.n_info)
        if ok or it == dd_iters:
            break
        c_hat = _fec_encode(p, bits)
        z = np.empty_like(m)
        z[:, lay.sync_groups] = ms
        z[:, lay.pay_groups] = m[:, lay.pay_groups] * (1.0 - 2.0 * (c_hat[lay.slot_bit[phases]] ^ lay.slot_pn[phases]))
        w = np.zeros_like(m)
        for g in range(lay.G):
            for c in range(ncls):
                sel = valid[:, g] & (cls[:, g] == c)
                if sel.sum() < 20:
                    continue
                zz = z[sel, g]
                w[sel, g] = max(zz.mean(), 0.0) / max(zz.var(), 0.05)
    c_hat = _fec_encode(p, bits)
    agree = float(np.mean(np.sign(acc) == (1.0 - 2.0 * c_hat))) if np.any(acc) else 0.0
    rho = float(np.sum(acc * (1.0 - 2.0 * c_hat)) / (np.sum(np.abs(acc)) + 1e-12))
    inf = {"pilot_score": pilot_score, "pilot_z": float(pilot_z), "codeword_agreement": agree, "soft_corr": rho,
           "dd_passes": it, "bits": bits, "gated": False}
    if return_acc:
        inf["acc"] = acc
    return ok, msg, inf


def _to_canon(audio, sr):
    return _resample(np.asarray(audio, dtype=np.float64), sr, CANON_SR)


def extract(audio, sr, n_payload_bytes: int, p: Params = BEST, search=True, search_window_s=6.0):
    """Retourne (ok_crc, payload_bytes, infos). Essaie la grille d'origine puis, si le CRC
    échoue, recherche le décalage (0..M-1) et la phase du cycle par les pilotes."""
    return extract_any(audio, sr, [n_payload_bytes], p, search, search_window_s)


def extract_any(audio, sr, lengths, p: Params = BEST, search=True, search_window_s=6.0):
    """Comme extract(), pour plusieurs longueurs de message possibles (ex. [48, 80] : format
    compact puis texte brut). Décodage direct de chaque format, puis UNE recherche de
    synchronisation commune (les puces pilotes ne dépendent pas de la longueur du message) et
    décodage des meilleurs candidats de chaque format. infos['n_bytes'] = longueur trouvée."""
    lays = [Layout(p, int(nb)) for nb in lengths]
    y = _to_canon(audio, sr)
    C, n = analyze(y, p.M)
    F = C.shape[0]
    fr = np.arange(1, F - 1)
    best = None
    for nb, lay in zip(lengths, lays):
        ok, msg, inf = _decode_from_C(C, fr, fr % lay.P, lay, p)
        inf.update(offset=0, phase_shift=0, searched=False, n_bytes=int(nb))
        if ok:
            return ok, msg, inf
        if best is None or inf["pilot_score"] > best[2]["pilot_score"]:
            best = (ok, msg, inf)
    if not search:
        return best
    cands = sync_search_multi(y, lays, p, window_s=search_window_s)
    order = sorted(((score, i, tau, j0) for i, cl in enumerate(cands) for tau, j0, score in cl), reverse=True)
    cache = {}
    for score, i, tau, j0 in order:
        if tau == 0 and j0 == 0:
            continue                                   # déjà essayé
        if tau not in cache:
            cache[tau] = analyze(y[tau:], p.M)[0]
        C2 = cache[tau]
        fr2 = np.arange(1, C2.shape[0] - 1)
        lay = lays[i]
        ok2, msg2, inf2 = _decode_from_C(C2, fr2, (fr2 + j0) % lay.P, lay, p)
        inf2.update(offset=int(tau), phase_shift=int(j0), searched=True, sync_score=float(score),
                    n_bytes=int(lengths[i]))
        if ok2:
            return ok2, msg2, inf2
        if inf2["pilot_score"] > best[2].get("pilot_score", -1):
            best = (ok2, msg2, inf2)
    return best


@functools.lru_cache(maxsize=4)
def _mdct_matrix(M):
    """Matrice (M, 2M) de la MDCT fenêtrée : coefficients = T @ trame."""
    return np.ascontiguousarray(mdct_frames(np.eye(2 * M), M).T)


def _pilot_coeffs_all_offsets(seg, lay, p, W):
    """Coefficients MDCT des raies pilotes pour TOUS les décalages tau in [0, M) et trames
    f in [0, W), sous la forme (M, W, S, L). Chaque raie est une corrélation du signal avec
    une ligne de la matrice MDCT, calculée par FFT : S*L convolutions au lieu de M*W MDCT."""
    from scipy.signal import fftconvolve
    M = p.M
    bins = lay.bins[lay.sync_groups]                         # (S, L)
    T = _mdct_matrix(M)[bins.reshape(-1)]                    # (S*L, 2M)
    need = (W + 2) * M - 1
    c = fftconvolve(np.asarray(seg[:need], dtype=np.float64)[None, :], T[:, ::-1], mode="valid", axes=1)
    t = np.arange(M)[:, None] + M * np.arange(W)[None, :]    # (M, W) : début de trame
    X = c[:, t]                                              # (S*L, M, W)
    return X.reshape(bins.shape[0], bins.shape[1], M, W).transpose(2, 3, 0, 1)


def sync_search(y, lay, p, window_s=6.0, top=3, batch=16):
    """Recherche exhaustive (décalage tau en échantillons, phase de cycle j0) par corrélation
    des puces pilotes, pour un format de message."""
    return sync_search_multi(y, [lay], p, window_s, top, batch)[0]


def sync_search_multi(y, lays, p, window_s=6.0, top=3, batch=16):
    """sync_search pour plusieurs formats à la fois : les valeurs souples des puces pilotes
    (même clé, mêmes groupes) sont calculées une seule fois par décalage, puis repliées modulo
    le cycle P de chaque format et corrélées avec sa séquence pilote. Fenêtre d'analyse
    choisie dans la zone la plus énergique."""
    lay0 = lays[0]
    M = p.M
    W = max(8, int(window_s * CANON_SR / M))
    n = len(y)
    if n < (W + 3) * M:
        W = max(4, n // M - 3)
    e = np.convolve(np.add.reduceat(y[: (n // M) * M] ** 2, np.arange(0, (n // M) * M, M)),
                    np.ones(W + 2), "valid")
    s0 = int(np.argmax(e)) * M
    s0 = min(s0, max(0, n - (W + 3) * M))
    seg = y[s0: s0 + (W + 2) * M + M]
    pils = [np.fft.rfft(1.0 - 2.0 * l.sync_bits.astype(np.float64), axis=0) for l in lays]   # (P, S)
    scores = [np.empty((M, l.P)) for l in lays]
    fprime = s0 // M + 1 + np.arange(W)
    if p.sync_fast and not p.whiten:
        X = _pilot_coeffs_all_offsets(seg, lay0, p, W)                       # (M, W, S, L)
        m, _ = _soft_from_groups(X, lay0, p, lay0.sync_groups)               # (M, W, S)
        for i, l in enumerate(lays):
            R = np.zeros((M, l.P, l.S))
            np.add.at(R, (slice(None), fprime % l.P), m)
            Fr = np.fft.rfft(R, axis=1)
            scores[i][:] = np.fft.irfft(np.conj(Fr) * pils[i][None], n=l.P, axis=1).sum(axis=2)
    for t0 in (range(0, M, batch) if not (p.sync_fast and not p.whiten) else ()):
        taus = np.arange(t0, min(M, t0 + batch))
        frames = np.stack([frame_signal(seg, M, int(t), W) for t in taus])   # (b, W, 2M)
        Cb = mdct_frames(frames, M)                                          # (b, W, M)
        Vall, _ = _groups(Cb, lay0)                                          # (b, W, G, L)
        m, _ = _soft_from_groups(Vall[:, :, lay0.sync_groups], lay0, p, lay0.sync_groups)
        for i, l in enumerate(lays):
            R = np.zeros((len(taus), l.P, l.S))
            np.add.at(R, (slice(None), fprime % l.P), m)        # repli modulo P
            Fr = np.fft.rfft(R, axis=1)
            scores[i][taus] = np.fft.irfft(np.conj(Fr) * pils[i][None], n=l.P, axis=1).sum(axis=2)
    out = []
    for sc in scores:
        res = []
        for idx in np.argsort(sc, axis=None)[::-1][:top]:
            tau, j0 = np.unravel_index(idx, sc.shape)
            res.append((int(tau), int(j0), float(sc[tau, j0])))
        out.append(res)
    return out
