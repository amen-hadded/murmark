"""Serveur de l'interface, interrogé par HTTP comme le fait la page (python -m pytest tests -q)."""
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

import numpy as np
import pytest

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")))
from murmark import cli, interface as W, puces  # noqa: E402

from .test_core import SR, _music_like  # noqa: E402

AUTEUR = "A:Auteur Exemple|D:261222120000|H:"


class Client:
    def __init__(self, port):
        self.base = f"http://127.0.0.1:{port}"

    def __call__(self, chemin, corps=None, **entetes):
        """(code, en-têtes, octets) ; corps : dict envoyé en JSON, ou octets."""
        if isinstance(corps, dict):
            corps = json.dumps(corps).encode("utf-8")
        if corps is not None:
            entetes = {"X-WM": "1", "Content-Type": "application/json", **{k.replace("_", "-"): v for k, v in entetes.items()}}
        r = urllib.request.Request(self.base + chemin, data=corps, headers={k: v for k, v in entetes.items() if v is not None})
        try:
            with urllib.request.build_opener(_SansRenvoi).open(r, timeout=60) as rep:
                return rep.status, rep.headers, rep.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def json(self, chemin, corps=None):
        code, _, octets = self(chemin, corps)
        d = json.loads(octets)
        assert code == 200, d
        return d


class _SansRenvoi(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None


@pytest.fixture(scope="module")
def page():
    W.PISTES = W.Pistes()
    srv = W.Serveur(("127.0.0.1", 0), W.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield Client(srv.server_address[1])
    srv.shutdown()
    srv.server_close()
    shutil.rmtree(W.PISTES.dir, ignore_errors=True)


@pytest.fixture(scope="module")
def marque(page, tmp_path_factory):
    """Un son de 25 s envoyé par la page puis tatoué (format compact)."""
    f = str(tmp_path_factory.mktemp("son") / "essai.wav")
    cli.save(f, _music_like(25)[:, None].astype(np.float64), SR)
    with open(f, "rb") as h:
        code, _, r = page("/api/televerser?nom=essai.wav&role=source", h.read(), Content_Type="application/octet-stream")
    assert code == 200
    src = json.loads(r)
    return page.json("/api/inserer", {"source": src["id"], "methode": "optimisee", "texte": AUTEUR + src["sha1"]})


def _fragments(p):
    """Tableau (rangs de l'aigu au grave, colonnes) des fragments envoyés à la page."""
    return np.frombuffer(base64.b64decode(p["b64"]), np.int8).reshape(p["rangs"], p["cols"])


# --------------------------------------------------------------------------------------
# pages et fichiers
# --------------------------------------------------------------------------------------
def test_page_is_served_with_all_its_files(page):
    code, h, corps = page("/")
    assert code == 200 and h["Content-Type"].startswith("text/html") and "script-src 'self'" in h["Content-Security-Policy"]
    html = corps.decode("utf-8")
    liens = sorted(set(re.findall(r'(?:src|href)="(/static/[^"#]+)"', html)))
    assert len(liens) >= 4, liens
    for u in liens:
        code, h, corps = page(u)
        assert code == 200 and corps, u
        with open(os.path.join(W.WEB, u.rsplit("/", 1)[1]), "rb") as f:
            assert f.read() == corps, u
    assert "http" not in re.sub(r"http://www\.w3\.org/\S+", "", html), "la page doit fonctionner hors ligne"


def test_modules_import_only_names_that_exist():
    """Un seul nom absent dans un import empêcherait toute la page de démarrer."""
    js = {}
    for f in os.listdir(W.WEB):
        if f.endswith(".js"):
            with open(os.path.join(W.WEB, f), encoding="utf-8") as h:
                js[f] = h.read()
    vus = 0
    for f, code in js.items():
        importe = [(n, m) for bloc, m in re.findall(r'^import \{([^}]*)\} from "\./([a-z]+\.js)"', code, re.M) for n in bloc.split(",")]
        importe += [(n, m) for alias, m in re.findall(r'^import \* as (\w+) from "\./([a-z]+\.js)"', code, re.M)
                    for n in re.findall(r"(?<![\w.$])" + alias + r"\.([a-zA-Z]\w*)", code)]
        for n, m in importe:
            n = n.split(" as ")[0].strip()
            vus += 1
            nom = re.escape(n) + r"(?![\w$])"
            assert re.search(r"^export (?:async )?(?:function\*? |const |let |class )" + nom, js[m], re.M) \
                or re.search(r"^export (?:const|let) [^;]*[,\s]" + nom + r"\s*[=,;]", js[m], re.M), f"{f} : {n} absent de {m}"
    assert vus > 60


def test_server_refuses_other_sites_and_other_files(page):
    assert page("/", Host="exemple.test")[0] == 403                                # page étrangère pointant vers ce port
    assert page("/api/inserer", {}, X_WM=None)[0] == 403                             # formulaire posté depuis un autre site
    for u in ("/static/../interface.py", "/static/%2e%2e/interface.py", "/static/absent.js", "/rien"):
        assert page(u)[0] == 404, u
    code, _, r = page("/api/charger", b"{pas du json")
    assert code == 400 and json.loads(r)["erreur"] == {"fr": "JSON invalide", "en": "invalid JSON"}


# --------------------------------------------------------------------------------------
# images
# --------------------------------------------------------------------------------------
def test_spectrogram_axes_are_right(page):
    """Un son pur de 1 kHz qui commence à 1 s : bonne ligne, bonne colonne, bon niveau."""
    t = np.arange(3 * SR) / SR
    p = W.PISTES.ajouter(np.where(t < 1, 0.0, 0.5 * np.sin(2 * np.pi * 1000 * t)), SR, nom="pur", role="source")
    code, h, corps = page(f"/api/image/{p['id']}?cols=300&rows=200")
    m = json.loads(h["X-Image"])
    assert code == 200 and (m["cols"], m["rows"]) == (300, 200) and len(corps) == 3 * 300 + 300 * 200
    crete, niv = np.frombuffer(corps, np.int8, 600), np.frombuffer(corps, np.uint8, offset=900).reshape(200, 300)
    ligne = int(niv[:, 200].argmax())
    f = m["fmax"] * (m["fmin"] / m["fmax"]) ** ((ligne + 0.5) / 200)
    assert abs(f / 1000 - 1) < 0.03                                                  # lignes de l'aigu au grave, échelle logarithmique
    assert niv[ligne, 95] < niv[ligne, 105] - 60                                     # 1 s = colonne 100
    assert np.abs(crete[:190]).max() == 0 and 60 <= np.abs(crete[210:].astype(int)).max() <= 65
    code, h, corps = page(f"/api/image/{p['id']}?t0=0.9&t1=1.1&cols=100&rows=50")    # agrandi autour du début
    m = json.loads(h["X-Image"])
    assert abs(m["t0"] - 0.9) < 1e-3 and abs(m["t1"] - 1.1) < 1e-3 and len(corps) == 3 * 100 + 100 * 50
    assert page("/api/image/" + "0" * 32)[0] == 404


def test_example_sounds_and_their_thumbnails(page):
    ex = page.json("/api/catalogue")["exemples"]
    assert [e["nom"] for e in ex[:3]] == ["Trio", "Oud", "Darbouka"] and ex[0]["canaux"] == 2 and ex[0]["duree_s"] == 24
    code, h, corps = page("/api/vignette/0.png")
    assert code == 200 and h["Content-Type"] == "image/png" and corps[:8] == b"\x89PNG\r\n\x1a\n"
    assert page("/api/vignette/999.png")[0] == 404
    for _ in range(2):                                                               # un exemple rendu par la page se rouvre
        p = page.json("/api/charger", {"exemple": ex[0]["cle"]})
        assert page.json("/api/oublier", {"pistes": [p["id"]]}) == {"effacees": 1}


# --------------------------------------------------------------------------------------
# message, insertion, attaques en chaîne, lecture
# --------------------------------------------------------------------------------------
def test_message_size_while_typing(page):
    r = page.json("/api/charge", {"texte": AUTEUR + "a" * 40})
    assert r["format"] == "compact" and len(r["charge"]) == 2 * 48
    r = page.json("/api/charge", {"texte": "Enregistré à Tunis"})
    assert r["format"] == "texte" and bytes.fromhex(r["charge"]).decode("utf-8").rstrip("\0 ") == "Enregistré à Tunis"
    code, _, rep = page("/api/charge", {"texte": "x" * 81})
    e = json.loads(rep)["erreur"]
    assert code == 400 and "81" in e["fr"] and e["en"] == "message of 81 bytes > 80"


def test_attack_chain_equals_the_same_attacks_one_by_one(page, marque):
    """La page applique toutes les attaques en une demande : même son, à l'échantillon près, qu'une par une."""
    pid = marque["marque"]["id"]
    liste = [{"type": "mp3", "params": {"debit": 64}}, {"type": "passe_bas", "params": {"fc": 4000}}]
    c = page.json("/api/chaine", {"piste": pid, "attaques": liste, "extraire": {"methode": "optimisee", "direct": True, "puces": True}})
    assert [e["libelle"]["en"] for e in c["etapes"]] == ["MP3 64 kb/s", "Low-pass 4 kHz"]
    y, sr = W.mono(pid)
    for a in liste:
        y, sr = W.appliquer(W.construire(a["type"], a["params"], sr)[0], y, sr)
        y = np.clip(np.rint(y * 32768), -32768, 32767) / 32768                       # chaque étape passe par un fichier 16 bits
    p = W.PISTES.ajouter(y, sr, nom="une par une", role="externe", libelles=[])["id"]
    assert page(f"/audio/{c['piste']['id']}.wav")[2] == page(f"/audio/{p}.wav")[2]
    x = c["extraction"]
    assert x["trouve"] and x["identique"] and x["message"] == marque["marque"]["texte"]
    seule = page.json("/api/extraire", {"piste": p})                                 # lecture séparée : même résultat
    assert (seule["z_pilotes"], seule["message"]) == (x["z_pilotes"], x["message"])
    n = len(W.PISTES.items)
    r = page.json("/api/chaine", {"piste": pid, "attaques": liste, "garder": False, "extraire": {}})
    assert r["piste"] is None and len(W.PISTES.items) == n                           # recherche d'une limite : rien n'est gardé


def test_insert_attack_and_read_with_each_method(page, marque):
    r, pid = marque, marque["marque"]["id"]
    assert r["infos"]["format"] == "compact" and r["qualite"]["snr_db"] > 20
    t = page.json("/api/tester", {"piste": pid, "attaque": "coupe_debut"})           # le début manque : grille à retrouver
    assert t["trouve"] and t["identique"] and t["recherche_synchro"]
    c = page.json("/api/chaine", {"piste": pid, "attaques": [{"preset": "mp3_64k"}, {"type": "passe_bande", "params": {"bas": 300, "haut": 6000}}]})
    assert c["piste"]["libelles"] == [{"fr": "MP3 64 kb/s", "en": "MP3 64 kb/s"},
                                      {"fr": "Passe-bande 300 Hz à 6 kHz", "en": "Band-pass 300 Hz to 6 kHz"}]
    assert page.json("/api/extraire", {"piste": c["piste"]["id"]})["identique"]
    src = r["marque"]["parent"]
    assert not page.json("/api/extraire", {"piste": src, "methode": "optimisee"})["trouve"]   # son non marqué : rien
    d = page.json("/api/inserer", {"source": src, "methode": "dct", "texte": "ID:1234"})
    assert page.json("/api/tester", {"piste": d["marque"]["id"], "attaque": "aucune"})["identique"]


def test_a_sound_without_watermark_is_not_announced_as_marked(page):
    """La recherche du décalage garde le meilleur de très nombreux essais : ici, z dépasse 4 sans aucun filigrane."""
    oud = page.json("/api/charger", {"exemple": page.json("/api/catalogue")["exemples"][1]["cle"]})
    r = page.json("/api/extraire", {"piste": oud["id"], "methode": "optimisee", "cle": "cle 1 9"})
    assert not r["trouve"] and 4 < r["z_pilotes"] < r["seuil_z"]


def test_message_tape_of_the_optimized_method(page, marque):
    pid = marque["marque"]["id"]
    q = page.json("/api/extraire", {"piste": pid, "puces": True})["puces"]
    v = _fragments(q)
    assert q["cycle_s"] == marque["infos"]["cycle_s"] and len(q["bords_hz"]) == q["rangs"] + 1
    assert 600 <= q["bords_hz"][0] < q["bords_hz"][-1] <= 4200
    assert v.min() >= puces.VIDE and np.all((v == puces.VIDE) | (np.abs(v.astype(int)) >= 63))
    assert q["justes_pct"] == pytest.approx(100 * np.mean(v[v != puces.VIDE] > 0), abs=0.1) and q["justes_pct"] > 75
    assert len(q["copies"]) == int(np.ceil(25 / q["cycle_s"])) and all(p > 70 for _, p in q["copies"])
    faux = page.json("/api/chaine", {"piste": pid, "attaques": [{"type": "passe_bas", "params": {"fc": 2000}}],
                                     "extraire": {"methode": "optimisee", "puces": True}})["extraction"]["puces"]
    juste = lambda w: np.array([np.mean(r[r != puces.VIDE] > 0) for r in w])         # noqa: E731
    aigu, grave = juste(_fragments(faux))[:4].mean(), juste(_fragments(faux))[-3:].mean()
    assert grave > 0.7 and abs(aigu - 0.5) < 0.1                                     # au-dessus de la coupure : une chance sur deux
    src = marque["marque"]["parent"]
    assert page.json("/api/extraire", {"piste": src, "methode": "optimisee", "puces": True}).get("puces") is None


@pytest.mark.parametrize("methode", ["dct", "dwt_dct"])
def test_message_tape_agrees_with_the_report_reader(methode):
    """Les fragments montrés pour les méthodes du rapport redonnent exactement le texte que lit son code."""
    w = W._ctx_origine().watermarker
    texte = "A:Auteur Exemple|D:261222120000|H:" + "0123456789abcdef" * 2
    x = _music_like(20).astype(np.float64)
    marquer = w.embed_watermark_dwt_dct if methode == "dwt_dct" else w.embed_watermark
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        y = np.asarray(marquer(x, texte.ljust(80), modulation_strength=0.02), np.float64)
    y = y + np.random.default_rng(1).normal(0, 0.012, len(y))                         # assez de bruit pour des erreurs de lecture
    lu, _, erreur = W.extraire_origine(y, methode)
    assert erreur is None
    q = puces.origine(y, SR, texte, methode, w)
    z = _fragments(q).T
    L = w._auto_segment_length(len(y), 640)
    taille, dwt = (L // 2, True) if methode == "dwt_dct" else (L, False)
    seg, _ = puces._positions(len(y) // L, 640, w.seed, w.n_coeffs, int(taille * w.band_lower_pct / 100),
                              int(taille * w.band_upper_pct / 100), 123 if dwt else 0)
    attendu = np.array([(b >> i) & 1 for b in texte.ljust(80).encode() for i in range(7, -1, -1)])
    votes = np.where(z[seg] > 0, 1, -1) * (2 * attendu[:, None] - 1)
    octets = np.packbits(votes.sum(axis=1) >= 0).tobytes()
    assert octets.decode("utf-8", "replace") == lu
    assert 50 < q["justes_pct"] < 100


# --------------------------------------------------------------------------------------
# fichiers temporaires
# --------------------------------------------------------------------------------------
def test_unused_sounds_are_deleted_but_never_the_users_file(page, tmp_path):
    f = str(tmp_path / "original.wav")
    cli.save(f, _music_like(2)[:, None].astype(np.float64), SR)
    sur_place = W.charger_source(f, "original.wav")                                  # fichier lu là où il est
    with open(f, "rb") as h:
        envoye = json.loads(page("/api/televerser?nom=envoi.wav&role=source", h.read())[2])
    copie = W.PISTES.items[envoye["id"]]["fichier"]                                  # copie faite par le serveur
    assert os.path.exists(copie) and "fichier" not in envoye
    ids = [sur_place["id"], envoye["id"]]
    assert page.json("/api/oublier", {"pistes": ids + ["0" * 32, 5, "../x"]}) == {"effacees": 2}
    assert not any(os.path.exists(W.PISTES.chemin(p)) for p in ids) and not os.path.exists(copie)
    assert os.path.exists(f)
    assert page(f"/audio/{ids[0]}.wav")[0] == 404
    assert page("/api/oublier", {"pistes": "tout"})[0] == 400


def test_folders_left_by_a_stopped_server_are_cleaned(tmp_path):
    def dossier(nom, numero=None, age_s=0):
        d = tmp_path / nom
        d.mkdir()
        (d / "a.wav").write_bytes(b"")
        if numero is not None:
            (d / W.NUMERO).write_text(str(numero))
        if age_s:
            os.utime(d, (time.time() - age_s,) * 2)
    fini = subprocess.Popen([sys.executable, "-c", "pass"])
    fini.wait()
    dossier(W.PREFIXE + "arrete", fini.pid)
    dossier(W.PREFIXE + "ouvert", os.getpid(), 9 * 86400)
    dossier(W.PREFIXE + "sans_numero_recent")
    dossier(W.PREFIXE + "sans_numero_vieux", None, 2 * 86400)
    dossier("autre_programme", None, 9 * 86400)
    assert sorted(W.effacer_anciens(str(tmp_path))) == [W.PREFIXE + "arrete", W.PREFIXE + "sans_numero_vieux"]
    assert sorted(os.listdir(tmp_path)) == ["autre_programme", W.PREFIXE + "ouvert", W.PREFIXE + "sans_numero_recent"]
