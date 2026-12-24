"""Seuil de masquage par raie MDCT, utilisé UNIQUEMENT à l'insertion pour borner l'amplitude
du filigrane (le décodeur n'en a pas besoin).

Modèle : inspiré du modèle psychoacoustique 1 de MPEG-1 (ISO/IEC 11172-3, annexe D) :
  - spectre de puissance par trame (Hann, 2M échantillons, mêmes trames que la MDCT),
    calibré pour qu'un sinus pleine échelle donne 96 dB au pic ;
  - composantes TONALES = maxima locaux dépassant leurs voisins de 7 dB (voisinage croissant
    avec la fréquence), niveau = somme des 3 raies ; composantes NON TONALES = énergie restante
    par bande critique (1 Bark) ;
  - décimation : masqueurs sous le seuil absolu supprimés ; un seul masqueur tonal par 0,5 Bark ;
  - seuils individuels : X + av(z) + vf(dz, X) avec av_tm = -1,525 - 0,275 z - 4,5,
    av_nm = -1,525 - 0,175 z - 0,5 et la fonction d'étalement vf du modèle 1 (pente dépendant
    du niveau) ; seuil global = somme en puissance + seuil absolu (Terhardt).

Ce modèle est DIFFÉRENT de la mesure d'évaluation murmark/metrics.nmr_proxy (tonalité globale par
platitude spectrale, décalage de Johnston 14,5+z / 5,5 dB, étalement de Schroeder, bandes de
0,5 Bark) ; les deux reposent cependant sur les mêmes principes psychoacoustiques, donc la
mesure n'est pas totalement indépendante de l'insertion (limite signalée dans le compte rendu).
"""
from __future__ import annotations

import numpy as np

CANON_SR = 44100


def bark(f):
    f = np.asarray(f, dtype=np.float64)
    return 13.0 * np.arctan(0.00076 * f) + 3.5 * np.arctan((f / 7500.0) ** 2)


def ath_db(f):
    fk = np.maximum(np.asarray(f, dtype=np.float64), 20.0) / 1000.0
    return 3.64 * fk ** -0.8 - 6.5 * np.exp(-0.6 * (fk - 3.3) ** 2) + 1e-3 * fk ** 4


def _vf(dz, X):
    """Fonction d'étalement du modèle 1 (dB) ; dz = z_masqué - z_masqueur, X = niveau (dB)."""
    a = 0.4 * X + 6.0
    out = np.full(np.broadcast(dz, X).shape, -np.inf)
    out = np.where((dz >= -3) & (dz < -1), 17.0 * (dz + 1) - a, out)
    out = np.where((dz >= -1) & (dz < 0), a * dz, out)
    out = np.where((dz >= 0) & (dz < 1), -17.0 * dz, out)
    out = np.where((dz >= 1) & (dz < 8), -(dz - 1) * (17.0 - 0.15 * X) - 17.0, out)
    return out


class PsychoModel:
    def __init__(self, M=1024, sr=CANON_SR, f_max=7000.0):
        self.M, self.sr = M, sr
        N = 2 * M
        n = np.arange(N)
        self.win = 0.5 - 0.5 * np.cos(2 * np.pi * (n + 0.5) / N)
        self.mod = np.exp(-1j * np.pi * n / N)            # raies aux fréquences (k + 1/2) df
        df = sr / N
        self.freqs = (np.arange(M) + 0.5) * df
        self.z = bark(self.freqs)
        self.kmax = int(min(f_max, sr / 2 - df) / df)
        self.ath = ath_db(self.freqs)
        k0 = 100                                           # calibration : sinus pleine échelle -> 96 dB
        s = np.cos(2 * np.pi * self.freqs[k0] * n / sr)
        self.cal_db = 96.0 - 10 * np.log10(np.max(np.abs(np.fft.fft(s * self.win * self.mod)[:M]) ** 2))
        # voisinages tonals (modèle 1 à 48 kHz/1024 points, convertis en Hz puis en raies)
        f = self.freqs
        jmax = np.where(f < 2950, 94.0, np.where(f < 5950, 141.0, np.where(f < 11950, 281.0, 562.0)))
        self.jmax = np.maximum(2, np.round(jmax / df).astype(int))
        self.J = int(self.jmax[: self.kmax + 1].max())
        # bandes critiques de 1 Bark pour les masqueurs non tonals
        zb = np.floor(self.z[: self.kmax]).astype(int)
        self.cb_of_bin = zb
        self.ncb = int(zb.max()) + 1
        self.cb_center = np.array([int(np.round(np.mean(np.nonzero(zb == c)[0]))) if np.any(zb == c) else 0
                                   for c in range(self.ncb)])
        self.kappa = None
        # largeur de bande critique (Zwicker) en raies : le seuil du modèle 1 est le niveau d'un
        # son PUR juste masqué ; un bruit réparti sur une bande critique doit avoir une puissance
        # TOTALE inférieure à ce seuil, d'où une puissance admissible par raie = seuil / largeur.
        cbw_hz = 25.0 + 75.0 * (1.0 + 1.4 * (self.freqs / 1000.0) ** 2) ** 0.69
        self.cbw_lines = np.maximum(1.0, cbw_hz / df)

    # ------------------------------------------------------------------
    def spectrum_db(self, seg):
        X = np.fft.fft(seg * self.win * self.mod, axis=-1)[..., : self.M]
        P = (X.real ** 2 + X.imag ** 2)
        return 10 * np.log10(P + 1e-20) + self.cal_db, P

    def threshold_db(self, seg, bins):
        """seg : (F, 2M) trames ; bins : raies où le seuil est demandé. Retourne (F, len(bins)) dB."""
        L, P = self.spectrum_db(seg)
        F = L.shape[0]
        K, J = self.kmax, self.J
        # --- composantes tonales
        k = np.arange(3, K - J)
        Lk = L[:, k]
        tonal = (Lk > L[:, k - 1]) & (Lk >= L[:, k + 1])
        for j in range(2, J + 1):
            need = j <= self.jmax[k]
            cond = (Lk - L[:, k + j] >= 7.0) & (Lk - L[:, k - j] >= 7.0)
            tonal &= cond | ~need[None, :]
        Xtm = np.full((F, K), -np.inf)
        Xtm[:, k] = np.where(tonal, 10 * np.log10(P[:, k - 1] + P[:, k] + P[:, k + 1] + 1e-20) + self.cal_db, -np.inf)
        # --- énergie non tonale : raies hors voisinage des composantes tonales
        excl = np.zeros((F, K), dtype=bool)
        is_t = np.isfinite(Xtm)
        for j in range(0, J + 1):
            ok = is_t & (j <= self.jmax[:K])[None, :]
            if j == 0:
                excl |= ok
            else:
                excl[:, j:] |= ok[:, :-j]
                excl[:, :-j] |= ok[:, j:]
        Pn = np.where(excl, 0.0, P[:, :K])
        En = np.zeros((F, self.ncb))
        np.add.at(En.T, self.cb_of_bin, Pn.T)
        Xnm = 10 * np.log10(En + 1e-20) + self.cal_db              # (F, ncb) au centre de chaque bande
        # --- décimation : sous le seuil absolu ; un masqueur tonal par 0,5 Bark
        Xtm = np.where(Xtm >= self.ath[None, :K], Xtm, -np.inf)
        Xnm = np.where(Xnm >= self.ath[self.cb_center][None, :], Xnm, -np.inf)
        zK = self.z[:K]
        keep = np.isfinite(Xtm)
        for j in range(1, 40):
            close = np.abs(zK[j:] - zK[:-j]) < 0.5                  # paires (k, k+j) à moins de 0,5 Bark
            if not close.any():
                break
            a, b = Xtm[:, :-j], Xtm[:, j:]
            keep[:, :-j] &= ~(close[None, :] & (b > a))
            keep[:, j:] &= ~(close[None, :] & (a >= b))
        Xtm = np.where(keep, Xtm, -np.inf)
        # --- compactage des masqueurs tonals
        cnt = np.isfinite(Xtm).sum(axis=1)
        Kt = max(1, int(cnt.max()))
        order = np.argsort(~np.isfinite(Xtm), axis=1, kind="stable")[:, :Kt]
        zt = zK[order]
        Lt = np.take_along_axis(Xtm, order, axis=1)
        # --- seuils individuels + seuil global aux raies demandées
        zi = self.z[bins][None, :, None]
        tot = np.zeros((F, len(bins)))
        for zm, Xm, tonal_flag in ((zt, Lt, True), (np.broadcast_to(zK[self.cb_center], Xnm.shape), Xnm, False)):
            fin = np.isfinite(Xm)
            Xs = np.where(fin, Xm, 0.0)
            av = (-1.525 - 0.275 * zm - 4.5) if tonal_flag else (-1.525 - 0.175 * zm - 0.5)
            LT = Xs[:, None, :] + av[:, None, :] + _vf(zi - zm[:, None, :], Xs[:, None, :])
            LT = np.where(fin[:, None, :], LT, -np.inf)
            tot += np.sum(10 ** (LT / 10), axis=2)
        tot += 10 ** (self.ath[bins] / 10)[None, :]
        return 10 * np.log10(tot)

    # ------------------------------------------------------------------
    def calibrate_kappa(self):
        """Puissance d'analyse (|X|^2) produite par une modification MDCT de variance unité
        dans TOUTES les trames (inclut le recouvrement avec les trames voisines)."""
        if self.kappa is None:
            from .mdct import synthesize, analyze  # noqa
            M = self.M
            rng = np.random.default_rng(0)
            F = 40
            C = np.zeros((F, M))
            C[1:-1, 40:300] = rng.normal(size=(F - 2, 260))
            y = synthesize(C, M, (F - 1) * M)
            pad = np.zeros((F + 1) * M)
            pad[M: M + len(y)] = y
            segs = np.stack([pad[f * M: f * M + 2 * M] for f in range(4, F - 4)])
            _, P = self.spectrum_db(segs)
            self.kappa = float(P[:, 60:280].mean())
        return self.kappa

    def allowed_mdct_power(self, x, frames, bins, chunk=128):
        """Puissance de modification MDCT admissible (seuil de masquage) : (len(frames), len(bins)).
        x : signal à CANON_SR ; trame f = échantillons d'origine [fM - M, fM + M)."""
        M = self.M
        kap = self.calibrate_kappa()
        pad = np.zeros(len(x) + 4 * M)
        pad[M: M + len(x)] = x
        out = np.empty((len(frames), len(bins)))
        for s in range(0, len(frames), chunk):
            fr = frames[s: s + chunk]
            idx = fr[:, None] * M + np.arange(2 * M)[None, :]
            seg = pad[idx]
            thr = self.threshold_db(seg, bins)
            out[s: s + chunk] = 10 ** ((thr - self.cal_db) / 10) / self.cbw_lines[bins][None, :] / kap
        return out


_MODELS = {}


def model(M=1024):
    if M not in _MODELS:
        _MODELS[M] = PsychoModel(M)
    return _MODELS[M]
