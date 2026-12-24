"""Turbo-code pour la méthode optimisée (remplace le code convolutif K=7 quand Params.fec le dit).

Pourquoi : le diagnostic sur les fichiers de dev montre que le décodeur convolutif (K=7,
R=1/3, Viterbi souple) échoue dès que l'information mutuelle par bit codé descend sous ~0,46
bit, alors que la limite de Shannon pour R=1/3 est 0,33 bit. Un turbo-code de même rendement
fonctionne bien plus près de cette limite (gain attendu ~1 à 1,5 dB sur des messages de
400 à 700 bits), sans rien changer à l'insertion (même distorsion).

Construction (classique, celle du LTE / CDMA2000) :
  - deux codeurs convolutifs RÉCURSIFS systématiques à 8 états, rétroaction g0 = 13 (octal,
    1 + D^2 + D^3), parités g1 = 15 (1 + D + D^3) et, pour le rendement 1/5, g2 = 17 ;
  - entrelaceur S-aléatoire fixe (S = sqrt(K/2)) entre les deux codeurs ;
  - chaque codeur est ramené à l'état 0 par 3 bits de queue (transmis).
Décodage : max-log-MAP (BCJR) itératif, information extrinsèque pondérée par 0,7 ; le
décodeur est invariant à l'échelle globale des valeurs souples. Arrêt dès que le CRC-32 du
message est bon (vérifié après chaque demi-itération).

Convention des valeurs souples : r > 0 favorise le bit 0 (comme murmark/ecc.py).
"""
from __future__ import annotations

import functools

import numpy as np

NS, MEM = 8, 3
G_FB = 0o13
G_PAR = (0o15, 0o17)
XU = np.array([1.0, -1.0])            # bit 0 -> +1, bit 1 -> -1
EXT_SCALE = 0.7


def _coef(g, i):
    """Coefficient de D^i d'un polynôme à 4 coefficients écrit en octal (bit de poids fort = D^0)."""
    return (g >> (MEM - i)) & 1


@functools.lru_cache(maxsize=4)
def trellis(npar: int):
    """État s = (a_{t-1}, a_{t-2}, a_{t-3}) (a_{t-1} en poids fort). Retourne
    (suivant[s,u], signes des parités[s,u,j], entrée de terminaison[s], entrées de chaque état)."""
    nxt = np.zeros((NS, 2), dtype=np.int64)
    par = np.zeros((NS, 2, npar), dtype=np.uint8)
    term = np.zeros(NS, dtype=np.int64)
    for s in range(NS):
        a = [(s >> (MEM - 1 - k)) & 1 for k in range(MEM)]
        fb = 0
        for i in range(1, MEM + 1):
            fb ^= _coef(G_FB, i) & a[i - 1]
        term[s] = fb                                  # u = fb  =>  a_t = 0
        for u in (0, 1):
            a0 = u ^ fb
            reg = [a0] + a
            for j in range(npar):
                b = 0
                for i in range(MEM + 1):
                    b ^= _coef(G_PAR[j], i) & reg[i]
                par[s, u, j] = b
            nxt[s, u] = (a0 << (MEM - 1)) | (s >> 1)
    incoming = np.zeros((NS, 2), dtype=np.int64)      # indices aplatis (s*2+u) menant à chaque état
    fill = np.zeros(NS, dtype=np.int64)
    for s in range(NS):
        for u in (0, 1):
            ns = nxt[s, u]
            incoming[ns, fill[ns]] = s * 2 + u
            fill[ns] += 1
    assert np.all(fill == 2)
    return nxt, 1.0 - 2.0 * par.astype(np.float64), par, term, incoming


# Tentative réussie de la construction gloutonne pour les longueurs usuelles (message compact
# 48 o -> K=416 ; texte 80 o -> K=672). Sauter les tentatives connues comme ratées ne change
# RIEN au résultat (vérifié bit à bit, test tests/test_core.py) : on évite seulement de les rejouer.
_KNOWN_ATTEMPT = {416: 119, 672: 152}


def _greedy(order, S):
    """Une tentative S-aléatoire : prend, dans l'ordre `order`, la première valeur libre à plus
    de S de chacune des S dernières sorties. Compteur glissant : cnt[v + S] = nombre de sorties
    récentes à distance <= S de v. Retourne None si aucune valeur ne convient."""
    K = len(order)
    used = np.zeros(K, dtype=bool)
    cnt = np.zeros(K + 2 * S + 2, dtype=np.int32)
    out = np.empty(K, dtype=np.int64)
    for n in range(K):
        valid = ~used[order]
        valid &= cnt[order + S] == 0
        i = int(np.argmax(valid))
        if not valid[i]:
            return None
        c = order[i]
        out[n] = c
        used[c] = True
        cnt[c: c + 2 * S + 1] += 1
        if n - S >= 0:
            r = out[n - S]
            cnt[r: r + 2 * S + 1] -= 1
    return out


def _interleaver_search(K, start=0):
    rng = np.random.default_rng(20261221 + K)
    S0 = max(1, int(np.sqrt(K / 2.0)))
    for attempt in range(400):
        order = rng.permutation(K)
        S = max(1, S0 - attempt // 25)            # S diminue de 1 toutes les 25 tentatives ratées
        if attempt < start:
            continue
        out = _greedy(order, S)
        if out is not None:
            return out, attempt
    return rng.permutation(K), -1


@functools.lru_cache(maxsize=16)
def interleaver(K: int) -> np.ndarray:
    """Entrelaceur S-aléatoire déterministe : pour |i-j| <= S, |pi(i)-pi(j)| > S (S visé
    sqrt(K/2), réduit de 1 toutes les 25 tentatives gloutonnes ratées)."""
    start = _KNOWN_ATTEMPT.get(K, 0)
    out, attempt = _interleaver_search(K, start)
    if start and attempt != start:                 # garde-fou : refaire la recherche complète
        out, attempt = _interleaver_search(K, 0)
    return out


def coded_length(K: int, npar: int = 1) -> int:
    return K * (1 + 2 * npar) + 2 * MEM * (1 + npar)


def _rsc(u, npar):
    nxt, _, par, term, _ = trellis(npar)
    s = 0
    K = len(u)
    p = np.empty((K + MEM, npar), dtype=np.uint8)
    tail = np.empty(MEM, dtype=np.uint8)
    for t in range(K):
        p[t] = par[s, u[t]]
        s = nxt[s, u[t]]
    for t in range(MEM):
        ut = term[s]
        tail[t] = ut
        p[K + t] = par[s, ut]
        s = nxt[s, ut]
    assert s == 0
    return p, tail


def encode(info_bits, npar: int = 1) -> np.ndarray:
    u = np.asarray(info_bits, dtype=np.uint8)
    K = len(u)
    pi = interleaver(K)
    p1, t1 = _rsc(u, npar)
    p2, t2 = _rsc(u[pi], npar)
    return np.concatenate([u, p1[:K].T.ravel(), p2[:K].T.ravel(),
                           t1, p1[K:].ravel(), t2, p2[K:].ravel()]).astype(np.uint8)


def _bcjr(sys_in, Lp, tail_s, tail_p, npar, exact=False):
    """BCJR sur un codeur : max-log-MAP (exact=False) ou log-MAP exact (exact=True, entrées en
    LLR calibrés). sys_in = valeur souple systématique + a priori (K,) ; Lp (K, npar) ;
    queue : tail_s (3,), tail_p (3, npar). Retourne le LLR a posteriori (K,)."""
    nxt, psign, _, term, incoming = trellis(npar)
    K = len(sys_in)
    T = K + MEM
    S = np.concatenate([sys_in, tail_s])
    Pp = np.concatenate([Lp, tail_p], axis=0)
    g = 0.5 * (S[:, None, None] * XU[None, None, :] + np.einsum("tj,suj->tsu", Pp, psign))
    g[K:, np.arange(NS), 1 - term] = -np.inf          # queue : seule l'entrée de terminaison
    alpha = np.full((T + 1, NS), -np.inf)
    alpha[0, 0] = 0.0
    i0, i1 = incoming[:, 0], incoming[:, 1]
    comb = np.logaddexp if exact else np.maximum
    for t in range(T):
        c = (alpha[t][:, None] + g[t]).reshape(-1)
        a = comb(c[i0], c[i1])
        alpha[t + 1] = a - a.max()
    beta = np.full((T + 1, NS), -np.inf)
    beta[T, 0] = 0.0
    for t in range(T - 1, -1, -1):
        cb = g[t] + beta[t + 1][nxt]
        b = comb(cb[:, 0], cb[:, 1])
        beta[t] = b - b.max()
    m = alpha[:K, :, None] + g[:K] + beta[1:K + 1][:, nxt]
    if exact:
        return np.logaddexp.reduce(m[:, :, 0], axis=1) - np.logaddexp.reduce(m[:, :, 1], axis=1)
    return m[:, :, 0].max(axis=1) - m[:, :, 1].max(axis=1)


def decode(soft, K: int, npar: int = 1, iters: int = 8, check=None, exact=False):
    """Retourne (bits d'information (K,), ok, nombre de demi-itérations). `check(bits)` -> bool
    (ex. CRC) permet l'arrêt anticipé ; sans `check`, toutes les itérations sont faites.
    exact=True : log-MAP exact, sans pondération de l'extrinsèque (les entrées doivent alors
    être des LLR calibrés)."""
    scale = 1.0 if exact else EXT_SCALE
    r = np.asarray(soft, dtype=np.float64)
    o = 0
    Ls = r[o:o + K]; o += K
    Lp1 = r[o:o + npar * K].reshape(npar, K).T; o += npar * K
    Lp2 = r[o:o + npar * K].reshape(npar, K).T; o += npar * K
    t1s = r[o:o + MEM]; o += MEM
    t1p = r[o:o + MEM * npar].reshape(MEM, npar); o += MEM * npar
    t2s = r[o:o + MEM]; o += MEM
    t2p = r[o:o + MEM * npar].reshape(MEM, npar); o += MEM * npar
    pi = interleaver(K)
    Ls2 = Ls[pi]
    La1 = np.zeros(K)
    bits = (Ls < 0).astype(np.uint8)
    half = 0
    for it in range(iters):
        L1 = _bcjr(Ls + La1, Lp1, t1s, t1p, npar, exact)
        half += 1
        bits = (L1 < 0).astype(np.uint8)
        if check is not None and check(bits):
            return bits, True, half
        Le1 = scale * (L1 - Ls - La1)
        La2 = Le1[pi]
        L2 = _bcjr(Ls2 + La2, Lp2, t2s, t2p, npar, exact)
        half += 1
        post = np.empty(K)
        post[pi] = L2
        bits = (post < 0).astype(np.uint8)
        if check is not None and check(bits):
            return bits, True, half
        Le2 = scale * (L2 - Ls2 - La2)
        La1 = np.empty(K)
        La1[pi] = Le2
    return bits, False, half
