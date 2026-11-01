"""Prova il nuovo riassunto della home page, senza toccare il sistema.

Il riassunto che si vede in home page (l'estratto WordPress) una volta erano
le prime due frasi dell'articolo: chi apriva l'articolo se le ritrovava
davanti identiche. La nuova versione lo fa scrivere al modello: un teaser
che incuriosisca, senza copiare l'apertura.

Questo script NON pubblica niente e NON modifica nessun file: prende una o
più puntate dall'archivio, rifà l'estratto con il nuovo metodo e mostra il
confronto tra vecchio e nuovo. Quando il risultato ti convince, il resto
della catena (plugin del sito, WordPress, mail di riserva) non cambia:
loro prendono l'estratto da articolo_meta.json così com'è.

Uso:
  python prova_estratto.py                       la puntata più recente dell'archivio
  python prova_estratto.py archivio/puntate/2026-10-03_050_onestreamer
  python prova_estratto.py --tutte              tutte le puntate archiviate
  python prova_estratto.py --finto              senza modello (motore finto)
  python prova_estratto.py --numeri 3           prova le prime 3 puntate più recenti
"""
import argparse
import re
import sys
from html import unescape
from pathlib import Path

from kit import testi
from kit.util import RADICE, carica_config, carica_lingua, leggi_json


class Schermo:
    """I soliti messaggi di avanzamento, ma solo a schermo."""
    def vivo(self, t):
        print(f"   {t}")

    def scrivi(self, t):
        print(f"   {t}")

    def avviso(self, t):
        print(f"   ATTENZIONE: {t}")


def primo_paragrafo_da_html(p):
    """Ricava dal articolo.html il testo del primo paragrafo (l'apertura)."""
    m = re.search(r"<p>(.*?)</p>", p.read_text(encoding="utf-8"), re.S)
    if not m:
        return ""
    return unescape(re.sub(r"<[^>]+>", " ", m.group(1))).strip()


def motore(cfg, finto, avanz, lingua):
    if finto:
        from kit.llm import Finto
        return Finto(avanz, lingua)
    if cfg["motori"]["testo"] == "gemini":
        from kit.gemini import GeminiTesto
        llm = GeminiTesto(cfg["gemini_testo"], avanz)
    else:
        from kit.llm import Ollama
        llm = Ollama(cfg["modello_testo"], avanz)
    llm.controlla()
    return llm


def puntate_da_provare(args, cartella):
    if args.cartella:
        return [Path(args.cartella)]
    base = cartella / "puntate"
    if not base.exists():
        base = RADICE / "archivio" / "puntate"
    tutte = sorted(p for p in base.iterdir() if (p / "articolo_meta.json").exists())
    if args.tutte:
        return tutte
    if not tutte:
        sys.exit(f"Nessuna puntata con articolo in {base}. Prova: python prova_estratto.py <cartella>")
    return tutte[-args.numeri:]


def main():
    ap = argparse.ArgumentParser(description="Prova il nuovo estratto della home page.")
    ap.add_argument("cartella", nargs="?", help="cartella di una puntata (default: la più recente)")
    ap.add_argument("--tutte", action="store_true", help="tutte le puntate dell'archivio")
    ap.add_argument("--numeri", type=int, default=1, help="quante puntate recenti provare (default: 1)")
    ap.add_argument("--finto", action="store_true", help="senza modello: motore finto")
    args = ap.parse_args()

    cfg = carica_config()
    lingua = carica_lingua(cfg["lingue"][0])
    avanz = Schermo()
    llm = motore(cfg, args.finto, avanz, lingua)
    base = cfg.get("archivio_git") or (RADICE / "archivio")

    for d in puntate_da_provare(args, Path(base)):
        meta = leggi_json(d / "articolo_meta.json")
        sk = leggi_json(d / "scheda.json")
        testo = primo_paragrafo_da_html(d / "articolo.html")
        print(f"\n=== {d.name} ===")
        print(f"Titolo: {meta['titolo']}")
        print("\nVECCHIO ESTRATTO (in home adesso, prime frasi dell'articolo):")
        print(f"   {meta['estratto']}")
        nuovo = testi.estratto_home(llm, lingua, sk, meta["titolo"], testo, cfg["articolo"], avanz)
        parole = len(nuovo.split())
        diverso = "DIVERSO dall'apertura" if nuovo != meta["estratto"] else "uguale al vecchio"
        print(f"\nNUOVO ESTRATTO ({parole} parole, {len(nuovo)} caratteri, {diverso}):")
        print(f"   {nuovo}\n")


if __name__ == "__main__":
    main()
