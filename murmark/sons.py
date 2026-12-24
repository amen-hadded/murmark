"""Sons de démonstration fabriqués par calcul : aucun enregistrement n'est fourni avec le projet.

Une courte pièce en mode hijaz de ré, à trois voix : oud, darbouka et nappe. Les timbres sont des imitations
simples : corde pincée de Karplus et Strong pour l'oud, modes amortis et bruit filtré pour la darbouka, sommes
d'harmoniques pour la nappe. Tout est déterministe : même son, à l'échantillon près, à chaque lancement.

    fabriquer() -> [(nom, signal (échantillons, canaux)), ...]
"""
from __future__ import annotations

import functools

import numpy as np
from scipy.signal import butter, fftconvolve, sosfilt

SR = 44100
CROCHE = 0.3                    # secondes ; 100 à la noire, mesures de 8 croches
MESURES = 10
DUREE = MESURES * 8 * CROCHE    # 24 s

DEMI_TONS = {"do": 0, "re": 2, "mib": 3, "fa#": 6, "sol": 7, "la": 9, "sib": 10}
# une mesure par ligne, une croche par mot ; « . » : la note précédente continue de sonner
MELODIE = """
re4  mib4 fa#4 sol4 la4  sol4 fa#4 mib4
re4  .    fa#4 sol4 la4  sib4 la4  sol4
fa#4 sol4 la4  sib4 do5  sib4 la4  sol4
la4  .    sol4 fa#4 mib4 fa#4 re4  .
re4  fa#4 la4  re5  do5  sib4 la4  sol4
la4  sib4 do5  re5  mib5 re5  do5  sib4
la4  sib4 la4  sol4 fa#4 sol4 la4  fa#4
sol4 fa#4 mib4 fa#4 re4  mib4 re4  .
sib4 la4  sol4 fa#4 sol4 fa#4 mib4 re4
re4  .    .    .    .    .    .    .
"""
BASSES = ("re3", "re3", "re3", "la2", "re3", "sol2", "re3", "la2", "do3", "re3")
ACCORDS = (("re3", "la3", "re4"),) * 5 + (("sol3", "sib3", "re4"),) + (("re3", "la3", "re4"),) * 2 \
    + (("do3", "sol3", "mib4"), ("re3", "la3", "re4"))
RYTHME = ("dum", "tak", None, "tak", "dum", None, "tak", None)      # maqsoum


def frequence(note):
    demi_tons = DEMI_TONS[note[:-1]] + 12 * (int(note[-1]) - 4) - 9        # par rapport au la 4
    return 440.0 * 2 ** (demi_tons / 12)


def _filtre(x, genre, *coupures, ordre=2):
    return sosfilt(butter(ordre, coupures if len(coupures) > 1 else coupures[0], genre, fs=SR, output="sos"), x)


@functools.lru_cache(maxsize=None)
def _corde(note, cents, graine, t60=1.7, duree=2.4):
    """Karplus et Strong : une salve de bruit tourne dans une boucle accordée qui l'adoucit à chaque passage."""
    f = frequence(note) * 2 ** (cents / 1200)
    lisse, tour = 0.42, SR / f
    n = int(tour - lisse)
    b = tour - lisse - n                                     # partie fractionnaire du retard : note juste
    g = 10 ** (-3 / (f * t60))
    prises = g * np.convolve([1 - lisse, lisse], [1 - b, b])
    salve = _filtre(np.random.default_rng(graine).uniform(-1, 1, n), "lowpass", 5200)
    salve = salve - 0.8 * np.roll(salve, int(0.17 * n))      # corde pincée près du chevalet
    y = np.zeros(int(duree * SR) + n + 2)
    y[n + 2: 2 * n + 2] = salve
    for a in range(2 * n + 2, len(y), n):                    # un tour de boucle par bloc : rien ne dépend du bloc lui-même
        c = min(n, len(y) - a)
        y[a: a + c] = prises[0] * y[a - n: a - n + c] + prises[1] * y[a - n - 1: a - n - 1 + c] + prises[2] * y[a - n - 2: a - n - 2 + c]
    y = y[n + 2:]
    fin = int(0.05 * SR)
    y[-fin:] *= np.linspace(1, 0, fin)
    return y / np.abs(y).max()


def _poser(piste, son, t, niveau):
    a = int(round(t * SR))
    b = min(len(piste), a + len(son))
    piste[a:b] += niveau * son[: b - a]


def _oud():
    piste, rng = np.zeros(int(DUREE * SR)), np.random.default_rng(11)
    lignes = [l.split() for l in MELODIE.strip().splitlines()]
    assert len(lignes) == MESURES and all(len(l) == 8 for l in lignes)
    for m, ligne in enumerate(lignes):
        debut = m * 8 * CROCHE
        for i, note in enumerate(ligne):
            if note == ".":
                continue
            t, v = debut + i * CROCHE + rng.uniform(0, 0.008), (0.62 if i % 2 else 0.8) * rng.uniform(0.9, 1.05)
            _poser(piste, _corde(note, -1.5, 100 + i), t, v)                  # cordes doubles, à peine désaccordées
            _poser(piste, _corde(note, 1.8, 200 + i), t + 0.003, 0.7 * v)
        _poser(piste, _corde(BASSES[m], 0.0, 300 + m % 2), debut, 0.75)
    corps = _filtre(piste, "bandpass", 90, 480) * 0.5 + _filtre(piste, "bandpass", 700, 1500) * 0.25
    return piste + corps


@functools.lru_cache(maxsize=None)
def _frappe(genre):
    rng = np.random.default_rng({"dum": 21, "tak": 22, "ka": 23}[genre])
    t = np.arange(int(0.45 * SR)) / SR
    bruit = rng.normal(size=len(t))
    if genre == "dum":                                       # centre de la peau : grave, la hauteur descend un peu
        phase = 2 * np.pi * np.cumsum(82 + 38 * np.exp(-t / 0.03)) / SR
        y = np.sin(phase) * np.exp(-t / 0.13) + 0.10 * _filtre(bruit, "lowpass", 1800) * np.exp(-t / 0.012)
    else:                                                    # bord : modes courts et claquement
        modes = ((420, 0.045, 0.5), (930, 0.035, 0.6), (1510, 0.028, 0.45), (2260, 0.02, 0.3))
        y = sum(a * np.sin(2 * np.pi * f * t) * np.exp(-t / d) for f, d, a in modes)
        y = y + 0.55 * _filtre(bruit, "bandpass", 2200, 8500) * np.exp(-t / (0.022 if genre == "tak" else 0.012))
    y *= np.minimum(1, t / 0.0008)
    return y / np.abs(y).max()


def _darbouka(premiere=2):
    """Silencieuse avant la mesure « premiere »."""
    piste, rng = np.zeros(int(DUREE * SR)), np.random.default_rng(12)
    for m in range(premiere, MESURES - 1):
        for i, genre in enumerate(RYTHME):
            t = (m * 8 + i) * CROCHE + rng.uniform(0, 0.006)
            if genre:
                _poser(piste, _frappe(genre), t, (1.0 if i in (0, 4) else 0.7) * rng.uniform(0.88, 1.0))
            if i in (2, 5, 7) or (m % 4 == 3 and i == 6):    # petites notes de remplissage
                _poser(piste, _frappe("ka"), t + CROCHE / 2, 0.28 * rng.uniform(0.8, 1.1))
    _poser(piste, _frappe("dum"), (MESURES - 1) * 8 * CROCHE, 1.0)
    return piste


def _nappe():
    """Accords tenus en fondu, un peu désaccordés d'un canal à l'autre."""
    n, mesure = int(DUREE * SR), 8 * CROCHE
    out, t = np.zeros((n, 2)), np.arange(n) / SR
    for m, accord in enumerate(ACCORDS):
        a, b = max(0, int((m * mesure - 0.5) * SR)), min(n, int(((m + 1) * mesure + 0.5) * SR))
        env = np.interp(t[a:b], [m * mesure - 0.5, m * mesure + 0.5, (m + 1) * mesure - 0.5, (m + 1) * mesure + 0.5], [0, 1, 1, 0])
        for j, note in enumerate(accord):
            for k in range(1, 7):
                for c, cents in enumerate((-3, 3)):
                    f = k * frequence(note) * 2 ** (cents / 1200)
                    souffle = 1 + 0.35 * np.sin(2 * np.pi * (0.11 + 0.05 * j + 0.03 * k) * t[a:b] + c)
                    out[a:b, c] += env * souffle * np.sin(2 * np.pi * f * t[a:b] + 1.3 * j + k) / k ** 1.4
    return out / np.abs(out).max()


def _salle(x, graine, t60=1.1):
    """Réverbération : bruit qui s'éteint, un tirage par canal."""
    t = np.arange(int(1.3 * SR)) / SR
    h = np.random.default_rng(graine).normal(size=len(t)) * 10 ** (-3 * t / t60) * np.minimum(1, t / 0.012)
    h = _filtre(h, "bandpass", 180, 5500)
    return fftconvolve(x, h / np.sqrt(np.sum(h ** 2)))[: len(x)]


def _finir(x, crete=0.8):
    """Niveau, entrée et sortie en fondu, souffle très faible (aucun silence numérique)."""
    x = x / np.abs(x).max() * crete
    x = x + np.random.default_rng(31).normal(0, 10 ** (-80 / 20), x.shape)
    n, a, b = len(x), int(0.01 * SR), int(1.2 * SR)
    env = np.ones(n)
    env[:a], env[n - b:] = np.linspace(0, 1, a), np.cos(np.linspace(0, np.pi / 2, b)) ** 2
    return x * env[:, None]


def fabriquer():
    oud, darbouka, nappe = _oud(), _darbouka(), _nappe()
    oud, darbouka = oud / np.abs(oud).max(), darbouka / np.abs(darbouka).max()
    sec = np.stack([0.95 * oud + 0.42 * darbouka, 0.75 * oud + 0.60 * darbouka], axis=1) + 0.16 * nappe
    envoi = 0.8 * oud + 0.35 * darbouka
    trio = sec + 0.16 * np.stack([_salle(envoi, 41), _salle(envoi, 42)], axis=1)
    seul = (oud + 0.14 * _salle(oud, 43))[:, None]
    frappes = _darbouka(0)[: int(8 * 8 * CROCHE * SR)]
    frappes = (frappes + 0.10 * _salle(frappes, 44))[:, None]
    return [("Trio", _finir(trio)), ("Oud", _finir(seul)), ("Darbouka", _finir(frappes))]
