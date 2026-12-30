#!/usr/bin/env python3
"""News settimanale «Amazon KDP» per andreamanini.it.

Cosa fa, una volta a settimana:
  1. raccoglie le novità ufficiali di Amazon KDP degli ultimi giorni:
     - gli avvisi in evidenza nella pagina di aiuto di KDP (letti dal programma);
     - gli annunci ufficiali (KDP Community, pagine di aiuto KDP, Amazon Ads)
       trovati con la ricerca web di Gemini. Si tengono solo link di Amazon.
  2. scarta quelle già raccontate (elenco in archivio/news-kdp/visti.json);
  3. se non c'è niente di nuovo, non esce niente;
  4. altrimenti Gemini scrive una news unica in italiano semplice, con i link
     agli annunci originali; il programma disegna la copertina;
  5. salva tutto in archivio/news-kdp/<data>_kdp/. Il plugin del sito la va
     a prendere da lì e la pubblica nella categoria «Amazon KDP».

  python news_kdp.py            settimana normale
  python news_kdp.py --giorni 14   guarda più indietro
  python news_kdp.py --prova       scrive tutto ma non segna niente come "visto"
"""
import argparse
import datetime as dt
import hashlib
import json
import re
import sys

import requests
from bs4 import BeautifulSoup

from kit.avvisi import Avanzamento
from kit.copertina import disegna
from kit.gemini import BASE, Chiavi, GeminiTesto, chiama
from kit.llm import estrai_json
from kit.util import RADICE, carica_config, carica_segreti

CARTELLA = RADICE / "archivio" / "news-kdp"
VISTI = CARTELLA / "visti.json"
PAGINA_AIUTO = "https://kdp.amazon.com/en_US/help/topic/G200634280"
DOMINI_AMAZON = re.compile(r"^https?://([a-z0-9-]+\.)*(amazon\.[a-z.]+|kdpcommunity\.com|aboutamazon\.[a-z.]+)/", re.I)
CATEGORIA = "Amazon KDP"
MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio",
        "agosto", "settembre", "ottobre", "novembre", "dicembre"]

# Colori delle copertine: stesso stile, una tavolozza diversa ogni settimana.
TAVOLOZZE = [
    {"fondo": "#14213D", "griglia": "#1E2F55", "linee": "#FF9900", "accento": "#FFE0B0"},
    {"fondo": "#0F2E2A", "griglia": "#18443E", "linee": "#FFB347", "accento": "#FFF0D0"},
    {"fondo": "#2A1438", "griglia": "#3C1F50", "linee": "#FF9F43", "accento": "#FFE4C4"},
    {"fondo": "#1B1B1B", "griglia": "#2A2A2A", "linee": "#FFA41C", "accento": "#FFF3D6"},
    {"fondo": "#0B2545", "griglia": "#13355F", "linee": "#F7B32B", "accento": "#FFF1C7"},
    {"fondo": "#3A1C14", "griglia": "#4E2A1F", "linee": "#FFC15E", "accento": "#FFF5DC"},
]


def chiave(titolo):
    t = re.sub(r"[^a-z0-9]+", " ", titolo.lower()).strip()
    return hashlib.sha1(t.encode()).hexdigest()[:16]


def leggi_visti():
    try:
        return json.loads(VISTI.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def avvisi_pagina_aiuto(avanz):
    """Gli avvisi in evidenza (NEW / ANNOUNCEMENT) della pagina di aiuto di KDP."""
    try:
        r = requests.get(PAGINA_AIUTO, timeout=60, headers={"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
    except requests.RequestException as e:
        avanz.avviso(f"pagina di aiuto KDP non raggiungibile ({e})")
        return []
    s = BeautifulSoup(r.text, "lxml")
    for x in s.select("script, style, nav, header, footer"):
        x.decompose()
    righe = [r for r in s.get_text("\n", strip=True).split("\n") if r.strip(" .")]
    voci = []
    for i, riga in enumerate(righe):
        if riga in ("NEW", "ANNOUNCEMENT", "UPDATE") and i + 2 < len(righe):
            titolo, testo = righe[i + 1], []
            for r2 in righe[i + 2:i + 12]:
                if r2 in ("NEW", "ANNOUNCEMENT", "UPDATE", "ALERT", "Are you new?"):
                    break
                testo.append(r2)
            voci.append({"titolo": titolo, "data": "", "riassunto": " ".join(testo),
                         "url": PAGINA_AIUTO, "fonte": "pagina di aiuto KDP"})
    return voci


def leggi_lista_json(testo):
    """Legge una lista JSON anche se il modello aggiunge testo o scrive gli
    oggetti uno dopo l'altro senza parentesi quadre."""
    t = testo.strip()
    a, b = t.find("["), t.rfind("]")
    if a != -1 and b > a:
        try:
            v = json.loads(t[a:b + 1])
            if isinstance(v, list):
                return v
        except ValueError:
            pass
    dec, voci, i = json.JSONDecoder(), [], 0
    while True:
        i = t.find("{", i)
        if i == -1:
            return voci
        try:
            obj, fine = dec.raw_decode(t, i)
            if isinstance(obj, dict):
                voci.append(obj)
            i = fine
        except ValueError:
            i += 1


def annunci_dal_web(cfg, avanz, giorni):
    """Annunci ufficiali degli ultimi giorni, trovati con la ricerca web di Gemini."""
    oggi = dt.date.today()
    dal = oggi - dt.timedelta(days=giorni)
    domanda = (
        f"Find the official announcements published by Amazon Kindle Direct Publishing (KDP) "
        f"between {dal.isoformat()} and {oggi.isoformat()}: posts in the KDP Community "
        f"Announcements board (kdpcommunity.com), new KDP Help pages (kdp.amazon.com), "
        f"Kindle+/KDP Select fund announcements, Amazon Ads changes for authors. "
        f"Only official Amazon sources, no blogs. Answer ONLY with a JSON list, each item: "
        f'{{"titolo": "...", "data": "YYYY-MM-DD", "riassunto": "2-4 sentences in English with the '
        f'concrete facts: dates, amounts, countries", "url": "the official Amazon page"}}. '
        f"If there is nothing, answer []."
    )
    corpo = {"contents": [{"role": "user", "parts": [{"text": domanda}]}],
             "tools": [{"google_search": {}}],
             "generationConfig": {"temperature": 0.1}}
    chiavi = Chiavi(avanz, "Gemini ricerca")
    # Con la chiave gratuita la ricerca web risponde sempre "troppe richieste":
    # si parte direttamente da quella a pagamento, se c'è (costa pochi centesimi).
    chiavi.passa_alla_prossima("la ricerca web gratuita ha un limite troppo basso")
    modelli = [cfg["gemini_testo"]["modello"]] + list(cfg["gemini_testo"].get("modelli_riserva", []))
    voci = None
    # La ricerca web gratuita ha un limite basso: se tutti i modelli dicono "troppe
    # richieste" con la chiave gratuita, si riprova con la chiave a pagamento.
    for giro in range(2):
        for modello in modelli:
            try:
                d = chiama(chiavi, f"{BASE}/models/{modello}:generateContent", corpo, avanz, tentativi=2)
                testo = "".join(p.get("text", "") for p in
                                ((d.get("candidates") or [{}])[0].get("content", {}).get("parts", [])))
                voci = leggi_lista_json(testo)
                break
            except Exception as e:     # un modello che non risponde non ferma la news
                avanz.avviso(f"ricerca web con {modello} (chiave {chiavi.tipo}) non riuscita ({str(e)[:120]})")
        if voci is not None or not chiavi.passa_alla_prossima("ricerca web: limite della chiave gratuita"):
            break
    if voci is None:
        return []
    buone = []
    for v in voci if isinstance(voci, list) else []:
        url = str(v.get("url", ""))
        if not v.get("titolo") or not DOMINI_AMAZON.match(url):
            continue                     # solo fonti Amazon
        try:
            if v.get("data") and dt.date.fromisoformat(v["data"][:10]) < dal:
                continue                 # troppo vecchia
        except ValueError:
            pass
        v["fonte"] = "annuncio ufficiale"
        buone.append(v)
    return buone


SCHEMA = {
    "type": "object",
    "properties": {
        "titolo": {"type": "string"},
        "estratto": {"type": "string"},
        "tag": {"type": "array", "items": {"type": "string"}},
        "html": {"type": "string"},
    },
    "required": ["titolo", "estratto", "tag", "html"],
}

SISTEMA = """Scrivi la news settimanale «Amazon KDP» per il blog di Andrea Manini, autore indipendente
che pubblica su Amazon KDP. Lettori: autori indipendenti italiani, non tecnici.
Regole:
- Italiano semplice. Frasi corte, una idea per frase. Ogni termine tecnico spiegato la prima volta
  (KDP, ACOS, KENP, Kindle+ ecc.).
- Usa SOLO i fatti delle novità che ti do. Non inventare date, cifre o regole.
- Per ogni novità: un titoletto <h2> scritto da te, poi 2-4 frasi su cosa cambia e da quando,
  poi una frase che inizia con "Cosa significa per te:" con l'effetto pratico per un autore.
- Ordina le novità dalla più importante per un autore italiano alla meno importante.
- Niente introduzioni lunghe: al massimo due frasi prima della prima novità.
- Niente frasi fatte, niente "in conclusione", niente enfasi.
- HTML semplice: solo <p>, <h2>, <strong>, <ul>, <li>, <a>. Niente titolo principale <h1>.
- Il titolo deve dire la novità principale (non "Le novità della settimana").
- L'estratto: una o due frasi che dicono cosa contiene questa news, diverse ogni settimana.
- Tag: 3-6 parole chiave in italiano."""


def scrivi(cfg, avanz, novita):
    llm = GeminiTesto(cfg["gemini_testo"], avanz)
    elenco = "\n\n".join(
        f"[{i}] {v['titolo']}\nData: {v.get('data') or 'non indicata'}\nFatti: {v.get('riassunto', '')}\nFonte: {v['url']}"
        for i, v in enumerate(novita, 1))
    oggi = dt.date.today()
    utente = (f"Oggi è il {oggi.day} {MESI[oggi.month - 1]} {oggi.year}.\n\nNovità da raccontare:\n\n{elenco}\n\n"
              "Rispondi in JSON con titolo, estratto, tag, html.")
    r = llm.chat(SISTEMA, utente, "news KDP", schema=SCHEMA, temperatura=0.5, max_token=6000)
    fonti = "".join(f'<li><a href="{v["url"]}" rel="nofollow noopener" target="_blank">{v["titolo"]}</a></li>'
                    for v in novita)
    r["html"] = (r["html"].strip() +
                 f'\n<h2>Fonti ufficiali</h2>\n<ul>{fonti}</ul>\n'
                 '<p><em>Notizie riprese dagli annunci ufficiali di Amazon KDP e riscritte in italiano.</em></p>')
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--giorni", type=int, default=8)
    ap.add_argument("--prova", action="store_true")
    a = ap.parse_args()

    carica_segreti()
    cfg = carica_config(cloud=True)
    CARTELLA.mkdir(parents=True, exist_ok=True)
    passi = ["Raccolta novità", "Scrittura", "Copertina", "Salvataggio"]
    avanz = Avanzamento(passi, CARTELLA / "ultimo.log", telegram_attivo=True,
                        intestazione="📚 News settimanale Amazon KDP")

    avanz.inizia("Raccolta novità", "pagina di aiuto KDP e annunci ufficiali")
    visti = leggi_visti()
    tutte = avvisi_pagina_aiuto(avanz) + annunci_dal_web(cfg, avanz, a.giorni)
    nuove, viste_ora = [], set()
    for v in tutte:
        k = chiave(v["titolo"])
        if k in visti or k in viste_ora:
            continue
        viste_ora.add(k)
        nuove.append(v)
    if not nuove:
        avanz.fatto("Raccolta novità", "niente di nuovo")
        avanz.fine("Nessuna novità ufficiale di KDP questa settimana: niente news.")
        return 0
    avanz.fatto("Raccolta novità", f"{len(nuove)} novità nuove")

    avanz.inizia("Scrittura", "Gemini scrive la news in italiano")
    news = scrivi(cfg, avanz, nuove[:8])
    avanz.fatto("Scrittura", news["titolo"])

    oggi = dt.date.today().isoformat()
    d = CARTELLA / f"{oggi}_kdp"
    d.mkdir(parents=True, exist_ok=True)

    avanz.inizia("Copertina", "disegno")
    settimana = dt.date.today().isocalendar()[1]
    cfg_c = dict(cfg["copertina"])
    cfg_c["colori"] = TAVOLOZZE[settimana % len(TAVOLOZZE)]
    temi = ["libro documento testo", "grafico risultati", "rete connessioni", "strati memoria"]
    disegna(d / "copertina.jpg", f"kdp-{oggi}", [temi[settimana % len(temi)]], cfg_c)
    avanz.fatto("Copertina", "fatta")

    avanz.inizia("Salvataggio", d.name)
    (d / "articolo.html").write_text(news["html"], encoding="utf-8")
    meta = {"titolo": news["titolo"], "estratto": news["estratto"], "categoria": CATEGORIA,
            "tag": news.get("tag", [])[:6], "novita": nuove[:8]}
    (d / "articolo_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    if not a.prova:
        for v in nuove[:8]:
            visti[chiave(v["titolo"])] = {"titolo": v["titolo"], "url": v["url"], "uscita": oggi}
        VISTI.write_text(json.dumps(visti, ensure_ascii=False, indent=2), encoding="utf-8")
    avanz.manda_file(d / "copertina.jpg", f"«{news['titolo']}»", "foto")
    avanz.fatto("Salvataggio", "pronta per il sito")
    avanz.fine(f"News KDP pronta: «{news['titolo']}». Il plugin del sito la pubblica al prossimo controllo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
