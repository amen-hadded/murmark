"""python -m murmark             ouvre le banc d'essai dans le navigateur (interface.py)
python -m murmark embed ...   écrit un message dans un son (cli.py)
python -m murmark extract ... relit le message d'un son (cli.py)
"""
import sys


def main():
    if sys.version_info < (3, 12):                         # une ligne de original_code/rapport6.py n'est pas lisible avant
        print("Murmark needs Python 3.12 or later. / Murmark demande Python 3.12 ou plus récent.", file=sys.stderr)
        return 2
    if sys.argv[1:2] and sys.argv[1] in ("embed", "extract", "inserer", "extraire"):
        from .cli import main as lancer
    else:
        from .interface import main as lancer
    return lancer()


if __name__ == "__main__":
    sys.exit(main())
