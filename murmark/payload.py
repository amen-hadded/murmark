"""Charge utile compacte et SANS PERTE pour le format de message du rapport :

    « A:<auteur>|D:<12 chiffres>|H:<40 chiffres hexadécimaux> »   (80 caractères = 640 bits)

Le texte contient beaucoup de redondance : les balises « A: », « |D: », « |H: » sont fixes,
D (date AAMMJJhhmmss) tient sur 40 bits (10^12 < 2^40) et H (empreinte hexadécimale) sur 20
octets. Format compact, 48 octets (384 bits) :

    D (5 octets, gros-boutiste) | H (20 octets) | auteur UTF-8 (<= 23 octets, complété par 0x00)

unpack(pack(t)) == t.strip() pour tout texte conforme. Les espaces de bourrage (ljust(80) de
l'original) ne sont pas conservés, ce qui ne change rien au critère de succès du rapport, qui
compare les textes après strip(). Un texte non conforme (auteur trop long, H en majuscules, etc.)
renvoie None : l'appelant garde alors le mode texte brut.

Option HORS protocole du rapport : le message transporté est le même, mais l'encodage binaire
ne l'est pas.
"""
from __future__ import annotations

import re

PACKED_LEN = 48
_D_LEN, _H_LEN = 5, 20
AUTHOR_MAX = PACKED_LEN - _D_LEN - _H_LEN          # 23 octets UTF-8
_RE = re.compile(r"A:(?P<a>[^|\x00]*)\|D:(?P<d>[0-9]{12})\|H:(?P<h>[0-9a-f]{40})")


def pack(text: str) -> bytes | None:
    m = _RE.fullmatch(text.strip())
    if m is None:
        return None
    author = m["a"].encode("utf-8")
    if len(author) > AUTHOR_MAX:
        return None
    return (int(m["d"]).to_bytes(_D_LEN, "big") + bytes.fromhex(m["h"])
            + author.ljust(AUTHOR_MAX, b"\x00"))


def unpack(blob: bytes) -> str | None:
    if blob is None or len(blob) != PACKED_LEN:
        return None
    d = int.from_bytes(blob[:_D_LEN], "big")
    if d >= 10 ** 12:
        return None
    h = blob[_D_LEN:_D_LEN + _H_LEN].hex()
    raw = blob[_D_LEN + _H_LEN:]
    author_b = raw.rstrip(b"\x00")
    if b"\x00" in author_b:
        return None
    try:
        author = author_b.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if "|" in author:
        return None
    return f"A:{author}|D:{d:012d}|H:{h}"
