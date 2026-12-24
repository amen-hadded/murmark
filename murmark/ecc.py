"""Codage canal de la méthode optimisée.

- CRC-32 (zlib, gros-boutiste) ajouté au message : même contrôle d'intégrité que l'original.
- Code convolutif K=7, rendement 1/3, générateurs (133, 171, 165) octal (ceux du LTE),
  terminé par 6 bits de queue à zéro.
- Décodage de Viterbi à DÉCISIONS SOUPLES (l'original faisait : signe -> vote -> Hamming dur).

Convention des valeurs souples : r > 0 favorise le bit 0, r < 0 le bit 1 (BPSK 0->+1, 1->-1).
"""
from __future__ import annotations

import zlib

import numpy as np

K = 7
GENS = (0o133, 0o171, 0o165)
NSTATES = 1 << (K - 1)


def bytes_to_bits(b: bytes) -> np.ndarray:
    return np.unpackbits(np.frombuffer(b, dtype=np.uint8)).astype(np.uint8)


def bits_to_bytes(bits) -> bytes:
    bits = np.asarray(bits, dtype=np.uint8)
    n = len(bits) // 8 * 8
    return np.packbits(bits[:n]).tobytes()


def add_crc(payload: bytes) -> bytes:
    return payload + zlib.crc32(payload).to_bytes(4, "big")


def check_crc(data: bytes):
    if len(data) < 4:
        return False, b""
    msg, crc = data[:-4], data[-4:]
    return zlib.crc32(msg).to_bytes(4, "big") == crc, msg


def _parity(x):
    return bin(x).count("1") & 1


# tables : pour l'état s (6 bits, bit de poids fort = entrée la plus récente) et l'entrée u
_OUT = np.zeros((NSTATES, 2, len(GENS)), dtype=np.uint8)
_NEXT = np.zeros((NSTATES, 2), dtype=np.int64)
for s in range(NSTATES):
    for u in (0, 1):
        reg = (u << (K - 1)) | s
        _NEXT[s, u] = reg >> 1
        for j, g in enumerate(GENS):
            _OUT[s, u, j] = _parity(reg & g)
# prédécesseurs de chaque état : ns = (u<<5)|(s>>1)  =>  s = ((ns & 31) << 1) | b
_PRED = np.zeros((NSTATES, 2), dtype=np.int64)
for ns in range(NSTATES):
    for b in (0, 1):
        _PRED[ns, b] = ((ns & (NSTATES // 2 - 1)) << 1) | b
_IN_OF = (np.arange(NSTATES) >> (K - 2)).astype(np.uint8)  # bit d'entrée qui mène à ns
_SIGN = 1.0 - 2.0 * _OUT.astype(np.float64)  # (s, u, j) : +1 pour 0, -1 pour 1


def conv_encode(bits) -> np.ndarray:
    bits = np.concatenate([np.asarray(bits, dtype=np.uint8), np.zeros(K - 1, dtype=np.uint8)])
    s = 0
    out = np.empty(len(bits) * len(GENS), dtype=np.uint8)
    for t, u in enumerate(bits):
        out[t * 3: t * 3 + 3] = _OUT[s, u]
        s = _NEXT[s, u]
    return out


def coded_length(n_info_bits: int) -> int:
    return (n_info_bits + K - 1) * len(GENS)


def viterbi_decode(soft, n_info_bits: int):
    """soft : valeurs souples des bits codés (longueur coded_length(n)). Retourne les bits
    d'information (n) et la marge de métrique finale (diagnostic)."""
    soft = np.asarray(soft, dtype=np.float64)
    T = n_info_bits + K - 1
    r = soft[: T * 3].reshape(T, 3)
    pm = np.full(NSTATES, -np.inf)
    pm[0] = 0.0
    dec = np.zeros((T, NSTATES), dtype=np.uint8)
    u_ns = _IN_OF  # entrée associée à chaque état d'arrivée
    for t in range(T):
        # métrique de branche pour (prédécesseur b, état d'arrivée ns)
        cand = np.empty((2, NSTATES))
        for b in (0, 1):
            ps = _PRED[:, b]
            bm = (_SIGN[ps, u_ns, :] * r[t]).sum(axis=1)
            cand[b] = pm[ps] + bm
        if t >= n_info_bits:  # queue : seules les entrées 0 sont permises
            cand[:, u_ns == 1] = -np.inf
        choice = (cand[1] > cand[0]).astype(np.uint8)
        dec[t] = choice
        pm = np.where(choice == 1, cand[1], cand[0])
    # retour arrière depuis l'état 0 (code terminé)
    s = 0
    bits = np.zeros(T, dtype=np.uint8)
    for t in range(T - 1, -1, -1):
        bits[t] = _IN_OF[s]
        s = _PRED[s, dec[t, s]]
    finite = pm[np.isfinite(pm)]
    second = np.sort(finite)[-2] if len(finite) > 1 else -np.inf
    return bits[:n_info_bits], float(pm[0] - second)
