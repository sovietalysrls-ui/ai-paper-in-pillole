#!/usr/bin/env python3
"""Rubriche quotidiane di andreamanini.it: «Strumenti utili» e «Creator economy».

Ogni notte, tra le 4 e le 5 (ora italiana):
  1. legge le fonti USA delle due rubriche (feed RSS e GitHub Trending);
  2. scarta le notizie già viste (archivio/rubriche/<rubrica>/visti.json);
  3. Gemini sceglie al massimo 2 notizie in totale, solo se sono notizie vere;
  4. per ognuna Gemini verifica sul web le regole di pubblicazione:
       Strumenti utili: cosa fa, quanto costa, per chi è utile; fonte dell'azienda
                        oppure due fonti indipendenti. Se manca qualcosa, non esce.
       Creator economy: annuncio ufficiale della piattaforma come fonte primaria;
                        cosa cambia, da quando, cosa deve fare chi pubblica o vende.
  5. scrive un articolo breve in italiano (fatto, contesto, perché conta, link);
  6. disegna la copertina e salva in archivio/rubriche/<rubrica>/<data>_<titolo>/.
     Il plugin del sito la va a prendere da lì.
Se non c'è una notizia vera, non si pubblica niente.

  python rubriche.py              notte normale
  python rubriche.py --ore 72     guarda più indietro
  python rubriche.py --solo strumenti
"""
import argparse
import datetime as dt
import email.utils
import json
import re
import sys

import requests
from bs4 import BeautifulSoup

from kit.avvisi import Avanzamento
from kit.copertina import disegna
from kit.gemini import BASE, Chiavi, GeminiTesto, chiama
from kit.util import RADICE, carica_config, carica_segreti
from news_kdp import DOMINI_AMAZON, chiave, leggi_lista_json

ARCHIVIO = RADICE / "archivio" / "rubriche"
UA = {"User-Agent": "Mozilla/5.0 (compatible; andreamanini.it news reader)"}

RUBRICHE = {
    "strumenti": {
        "nome": "Strumenti utili",
        "categoria": "Strumenti utili",
        "fonti": [
            ("Product Hunt", "rss", "https://www.producthunt.com/feed"),
            ("GitHub Trending", "github", "https://github.com/trending?since=daily"),
            ("The Verge", "rss", "https://www.theverge.com/rss/index.xml"),
            ("Ars Technica", "rss", "https://feeds.arstechnica.com/arstechnica/index"),
        ],
        "cosa": ("lanci di nuovi strumenti digitali e AI per scrittura, traduzione, immagini, video, audio, "
                 "automazione e produttività; nuove funzioni importanti di strumenti noti; cambi di prezzo e "
                 "piani gratuiti; strumenti open source in forte crescita; integrazioni con Amazon KDP, WordPress, "
                 "YouTube, Spotify. Utili a chi lavora, scrive, pubblica o vende online. "
                 "NO notizie generiche di tecnologia, NO fuffa, NO giochi, NO hardware di consumo. "
                 "NO incidenti, attacchi informatici, fughe di dati, cause legali, politica e notizie sulle aziende AI: "
                 "quelle vanno nella rubrica «News AI», non qui."),
        # Notizie che NON sono su uno strumento: incidenti, attacchi, cause, politica.
        # Quelle appartengono alla rubrica «News AI» (fatta da un altro programma).
        "escludi": r"\b(breach|hack(ed|ers?)?|attack|leak(ed|s)?|lawsuit|sue[ds]?|court|fine[ds]?|ban(s|ned)?|"
                   r"apolog\w*|admit\w*|outage|vulnerab\w*|exploit|ransomware|layoffs?|regulat\w*|senate|congress|"
                   r"trump|executive order|security incident|privacy|data (exposure|sharing))\b",
        "tipi_ammessi": ["lancio", "nuova_funzione", "prezzo", "open_source"],
        # The Verge e Ars Technica parlano di tutto: da loro si prendono solo notizie
        # che nel titolo parlano chiaramente di un lancio, di una funzione o di un prezzo.
        "fonti_generiche": ["The Verge", "Ars Technica"],
        "serve_nel_titolo": r"\b(launch\w*|introduc\w*|unveil\w*|releas\w*|now available|rolls? out|rolling out|"
                            r"adds?|new feature|open[- ]source|free (plan|tier)|pricing|price|subscription|app|tool|beta)\b",
        "verifica": ("First classify the news: tipo_notizia must be one of: lancio (a new tool launched), "
                     "nuova_funzione (an important new feature of an existing tool), prezzo (price or free-plan change), "
                     "open_source (open source tool growing fast), altro (anything else: security incidents, data breaches, "
                     "lawsuits, company news, policy, opinions). If it is altro, set pubblicabile=false. "
                     "Then verify on the web this tool news. Answer what the tool does, how much it costs (exact price "
                     "or 'free' or the free plan limits) and who it is really useful for. Publish rule: the "
                     "company's own page OR two independent sources. If you cannot answer all three questions "
                     "with sources, set pubblicabile=false."),
        "colonne": ["cosa_fa", "prezzo", "per_chi"],
        "regole_articolo": ("Rispondi chiaramente a tre domande, ognuna con un titoletto <h2>: cosa fa, quanto costa, "
                            "per chi è utile davvero (e per chi no). Prezzo esatto in euro o dollari come nella "
                            "fonte. Mai tono promozionale, niente aggettivi entusiasti."),
        "temi": ["finestra strumento", "codice programma", "grafico risultati", "onde audio"],
        # Colore fisso della rubrica: verde acqua su fondo quasi nero
        "tavolozze": [{"fondo": "#07181A", "griglia": "#0F2A2D", "linee": "#22E6C1", "accento": "#C8FFF3"}],
    },
    "creator": {
        "nome": "Creator economy",
        "categoria": "Creator economy",
        "fonti": [
            ("Publishers Weekly", "rss", "https://www.publishersweekly.com/pw/feeds/recent/index.xml"),
            ("Good e-Reader", "rss", "https://goodereader.com/blog/feed"),
            ("TechCrunch", "rss", "https://techcrunch.com/feed/"),
            ("Alliance of Independent Authors", "rss", "https://selfpublishingadvice.org/feed/"),
            ("The Verge", "rss", "https://www.theverge.com/rss/index.xml"),
        ],
        "cosa": ("cambiamenti delle piattaforme dove creator, autori ed editori pubblicano e guadagnano, TRANNE "
                 "Amazon (KDP, Kindle, Audible, Amazon Ads hanno già la loro rubrica «Amazon KDP»): royalty e "
                 "pagamenti su Kobo, Apple Books, Google Play Libri, Spotify, YouTube, TikTok, Instagram, Substack, "
                 "Patreon, Etsy, Shopify; nuove funzioni di monetizzazione; cambi di algoritmo e visibilità; regole "
                 "su contenuti AI, copyright, trasparenza; aperture o chiusure di programmi e mercati. "
                 "NO notizie su Amazon, NO gossip, NO notizie su singoli creator famosi, NO finanza delle aziende."),
        # Le notizie su Amazon vanno solo nella rubrica settimanale «Amazon KDP».
        "escludi": r"\b(amazon|kdp|kindle|audible|acx)\b",
        "verifica": ("Verify on the web this platform news. Find the platform's official announcement (primary source, "
                     "required). Say what changes, from when (date), and what a creator, author or seller must do in "
                     "practice. Secondary sources only for context. If there is no official announcement, set "
                     "pubblicabile=false."),
        "colonne": ["cosa_cambia", "da_quando", "cosa_fare"],
        "regole_articolo": ("Spiega con titoletti <h2>: cosa cambia, da quando, cosa devi fare in pratica se pubblichi "
                            "o vendi online. Chi scrive pubblica libri su Amazon KDP e vende online: il punto di vista "
                            "è quello di chi questi cambiamenti li subisce, ma senza inventare esperienze personali."),
        "temi": ["rete connessioni", "documento testo", "grafico risultati", "strati dati"],
        # Colore fisso della rubrica: magenta su fondo quasi nero
        "tavolozze": [{"fondo": "#1A0816", "griglia": "#2C1026", "linee": "#FF3FA4", "accento": "#FFD0EA"}],
    },
}


# ---------------------------------------------------------------------
#  Raccolta (deterministica)
# ---------------------------------------------------------------------

def _data(testo):
    if not testo:
        return None
    try:
        d = email.utils.parsedate_to_datetime(testo)
    except (TypeError, ValueError):
        try:
            d = dt.datetime.fromisoformat(testo.replace("Z", "+00:00"))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d


def leggi_rss(nome, url, limite):
    r = requests.get(url, headers=UA, timeout=40)
    r.raise_for_status()
    s = BeautifulSoup(r.content, "lxml-xml")
    voci = []
    for it in s.find_all(["item", "entry"]):
        titolo = it.find("title").get_text(" ", strip=True) if it.find("title") else ""
        link = it.find("link")
        link = (link.get("href") or link.get_text(strip=True)) if link else ""
        tag_data = it.find("pubDate") or it.find("published") or it.find("updated") or it.find("date")
        quando = _data(tag_data.get_text(strip=True)) if tag_data else None
        desc = it.find("description") or it.find("summary") or it.find("content")
        testo = BeautifulSoup(desc.get_text(" ", strip=True), "lxml").get_text(" ", strip=True) if desc else ""
        if not titolo or not link:
            continue
        if quando and quando < limite:
            continue
        voci.append({"fonte": nome, "titolo": titolo, "url": link, "data": quando.date().isoformat() if quando else "",
                     "riassunto": " ".join(testo.split())[:500]})
    return voci


def leggi_github_trending(nome, url):
    r = requests.get(url, headers=UA, timeout=40)
    r.raise_for_status()
    s = BeautifulSoup(r.text, "lxml")
    voci = []
    for art in s.select("article.Box-row")[:25]:
        a = art.select_one("h2 a")
        if not a:
            continue
        repo = " ".join(a.get_text(" ", strip=True).split()).replace(" / ", "/")
        desc = art.select_one("p")
        oggi = art.find(string=re.compile(r"stars? today"))
        voci.append({"fonte": nome, "titolo": repo, "url": "https://github.com" + a.get("href", ""),
                     "data": dt.date.today().isoformat(),
                     "riassunto": ((desc.get_text(" ", strip=True) if desc else "") +
                                   (f" ({oggi.strip()})" if oggi else ""))[:500]})
    return voci


def raccogli(rub, ore, avanz):
    limite = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=ore)
    tutte = []
    for nome, tipo, url in rub["fonti"]:
        try:
            voci = leggi_github_trending(nome, url) if tipo == "github" else leggi_rss(nome, url, limite)
            avanz.scrivi(f"   {nome}: {len(voci)} voci")
            tutte += voci
        except Exception as e:      # una fonte giù non ferma la rubrica
            avanz.avviso(f"{nome} non raggiungibile ({str(e)[:100]})")
    return tutte


# ---------------------------------------------------------------------
#  Scelta, verifica, scrittura (AI)
# ---------------------------------------------------------------------

def scegli(llm, candidati, quante):
    righe = []
    for i, (k, v) in enumerate(candidati):
        righe.append(f"[{i}] rubrica={k} | {v['fonte']} | {v['titolo']} | {v['riassunto'][:300]}")
    regole = "\n".join(f"- rubrica={k}: {r['cosa']}" for k, r in RUBRICHE.items())
    sistema = ("Sei il caporedattore di un sito italiano per chi lavora, scrive, pubblica e vende online. "
               "Scegli solo notizie vere, nuove e concrete. Meglio nessuna notizia che una notizia debole.")
    utente = (f"Rubriche:\n{regole}\n\nCandidati di stanotte:\n" + "\n".join(righe) +
              f"\n\nScegli al massimo {quante + 2} candidati in ordine di valore per il lettore (i primi verranno "
              f"verificati; ne usciranno al massimo {quante}). Evita due notizie sullo stesso argomento. "
              "Se nessuno merita, lista vuota. Rispondi in JSON: "
              '{"scelte": [{"indice": 0, "motivo": "una frase"}]}')
    schema = {"type": "object", "properties": {"scelte": {"type": "array", "items": {"type": "object", "properties": {
        "indice": {"type": "integer"}, "motivo": {"type": "string"}}, "required": ["indice", "motivo"]}}},
        "required": ["scelte"]}
    r = llm.chat(sistema, utente, "scelta notizie", schema=schema, temperatura=0.2, max_token=2000)
    out = []
    for s in r.get("scelte", []):
        i = s.get("indice")
        if isinstance(i, int) and 0 <= i < len(candidati) and i not in [o[0] for o in out]:
            out.append((i, s.get("motivo", "")))
    return out


def leggi_oggetto_json(testo):
    """Un oggetto JSON nella risposta, anche dentro ```json ... ``` o con testo intorno."""
    a, b = testo.find("{"), testo.rfind("}")
    if a == -1 or b <= a:
        return None
    try:
        v = json.loads(testo[a:b + 1])
        return v if isinstance(v, dict) else None
    except ValueError:
        voci = [x for x in leggi_lista_json(testo) if isinstance(x, dict)]
        return voci[0] if voci else None


def verifica(cfg, avanz, rub, voce):
    """Ricerca web con Gemini: controlla le regole di pubblicazione della rubrica."""
    campi = ", ".join(f'"{c}": "..."' for c in rub["colonne"])
    if rub.get("tipi_ammessi"):
        campi = '"tipo_notizia": "' + "|".join(rub["tipi_ammessi"] + ["altro"]) + '", ' + campi
    domanda = (f"{rub['verifica']}\n\nNews: {voce['titolo']}\nSource: {voce['url']}\nSummary: {voce['riassunto']}\n\n"
               f'Answer ONLY with one JSON object: {{"pubblicabile": true/false, "motivo": "...", {campi}, '
               '"fatti": "4-8 sentences in English with the verified facts, numbers and dates", '
               '"fonte_ufficiale": "official URL or empty", "fonti": ["URL", "URL"]}')
    corpo = {"contents": [{"role": "user", "parts": [{"text": domanda}]}],
             "tools": [{"google_search": {}}], "generationConfig": {"temperature": 0.1}}
    chiavi = Chiavi(avanz, "Gemini verifica")
    chiavi.passa_alla_prossima("la ricerca web gratuita ha un limite troppo basso")
    modelli = [cfg["gemini_testo"]["modello"]] + list(cfg["gemini_testo"].get("modelli_riserva", []))
    for modello in modelli:
        try:
            d = chiama(chiavi, f"{BASE}/models/{modello}:generateContent", corpo, avanz, tentativi=2)
            testo = "".join(p.get("text", "") for p in
                            ((d.get("candidates") or [{}])[0].get("content", {}).get("parts", [])))
            obj = leggi_oggetto_json(testo)
            if obj:
                return obj
            motivo = (d.get("candidates") or [{}])[0].get("finishReason", "")
            avanz.avviso(f"verifica con {modello}: risposta non leggibile ({motivo}) «{testo[:200]}»")
        except Exception as e:
            avanz.avviso(f"verifica con {modello} non riuscita ({str(e)[:120]})")
    return {"pubblicabile": False, "motivo": "verifica non riuscita", "tecnico": True}


def regola_rispettata(chiave_rub, v):
    if not v.get("pubblicabile"):
        return False, v.get("motivo", "non pubblicabile")
    ammessi = RUBRICHE[chiave_rub].get("tipi_ammessi")
    if ammessi and str(v.get("tipo_notizia", "")).strip().lower() not in ammessi:
        return False, f"non è una notizia su uno strumento ({v.get('tipo_notizia') or 'tipo non indicato'})"
    fonti = [f for f in v.get("fonti", []) if isinstance(f, str) and f.startswith("http")]
    ufficiale = v.get("fonte_ufficiale") or ""
    for c in RUBRICHE[chiave_rub]["colonne"]:
        if not str(v.get(c, "")).strip():
            return False, f"manca «{c}»"
    if chiave_rub == "strumenti":
        domini = {re.sub(r"^www\.", "", re.sub(r"^https?://([^/]+).*", r"\1", f)) for f in fonti}
        if not ufficiale.startswith("http") and len(domini) < 2:
            return False, "né fonte dell'azienda né due fonti indipendenti"
    elif not ufficiale.startswith("http"):
        return False, "manca l'annuncio ufficiale della piattaforma"
    return True, ""


SCHEMA = {"type": "object", "properties": {
    "titolo": {"type": "string"}, "estratto": {"type": "string"},
    "tag": {"type": "array", "items": {"type": "string"}}, "html": {"type": "string"}},
    "required": ["titolo", "estratto", "tag", "html"]}


def scrivi(llm, rub, voce, ver):
    sistema = (f"Scrivi un articolo breve per la rubrica «{rub['nome']}» del blog di Andrea Manini (andreamanini.it). "
               "Lettori italiani che lavorano, scrivono, pubblicano o vendono online, non tecnici.\n"
               "Regole:\n- Italiano semplice, frasi corte, una idea per frase. Ogni termine tecnico spiegato.\n"
               "- 250-450 parole. Struttura: il fatto in due frasi, il contesto, poi i titoletti richiesti, "
               "chiudi con una riga \"Perché conta:\".\n"
               f"- {rub['regole_articolo']}\n"
               "- Usa SOLO i fatti verificati che ti do. Non inventare prezzi, date o funzioni.\n"
               "- Mai copiare testi promozionali. Niente enfasi, niente frasi fatte.\n"
               "- HTML semplice: <p>, <h2>, <strong>, <ul>, <li>, <a>. Niente <h1>.\n"
               "- Titolo concreto che dice la notizia. Estratto di 1-2 frasi che dice cosa c'è dentro.\n"
               "- Tag: 3-6 parole chiave in italiano.")
    dati = {c: ver.get(c, "") for c in rub["colonne"]}
    utente = (f"Notizia: {voce['titolo']}\nFonte: {voce['fonte']} {voce['url']}\n"
              f"Dati verificati: {json.dumps(dati, ensure_ascii=False)}\nFatti: {ver.get('fatti', '')}\n\n"
              "Rispondi in JSON con titolo, estratto, tag, html.")
    r = llm.chat(sistema, utente, f"articolo {rub['nome']}", schema=SCHEMA, temperatura=0.5, max_token=4000)
    link = []
    for u in [ver.get("fonte_ufficiale", "")] + list(ver.get("fonti", [])) + [voce["url"]]:
        if isinstance(u, str) and u.startswith("http") and u not in link:
            link.append(u)
    elenco = "".join(f'<li><a href="{u}" rel="nofollow noopener" target="_blank">{u}</a></li>' for u in link[:5])
    r["html"] = r["html"].strip() + f"\n<h2>Fonti</h2>\n<ul>{elenco}</ul>"
    return r


def slug(t):
    t = re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")
    return t[:40].strip("-") or "notizia"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ore", type=int, default=30)
    ap.add_argument("--max", type=int, default=2, help="notizie al massimo in totale")
    ap.add_argument("--solo", choices=list(RUBRICHE))
    a = ap.parse_args()

    carica_segreti()
    cfg = carica_config(cloud=True)
    ARCHIVIO.mkdir(parents=True, exist_ok=True)
    avanz = Avanzamento(["Raccolta", "Scelta", "Verifica e scrittura", "Salvataggio"], ARCHIVIO / "ultimo.log",
                        telegram_attivo=True, intestazione="📰 Rubriche: Strumenti utili e Creator economy")
    rubriche = [a.solo] if a.solo else list(RUBRICHE)

    avanz.inizia("Raccolta", "fonti USA")
    visti, candidati = {}, []
    for k in rubriche:
        f = ARCHIVIO / k / "visti.json"
        try:
            visti[k] = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            visti[k] = {}
        escludi = RUBRICHE[k].get("escludi")
        generiche = RUBRICHE[k].get("fonti_generiche", [])
        serve = RUBRICHE[k].get("serve_nel_titolo")
        for v in raccogli(RUBRICHE[k], a.ore, avanz):
            if escludi and re.search(escludi, f"{v['titolo']} {v['riassunto']}", re.I):
                continue
            if serve and v["fonte"] in generiche and not re.search(serve, v["titolo"], re.I):
                continue
            ck = chiave(v["titolo"])
            if ck in visti[k] or v["url"] in {x.get("url") for x in visti[k].values()}:
                continue
            if any(chiave(c[1]["titolo"]) == ck for c in candidati):
                continue
            candidati.append((k, v))
    avanz.fatto("Raccolta", f"{len(candidati)} notizie nuove da valutare")
    if not candidati:
        avanz.fine("Nessuna notizia nuova nelle fonti: stanotte non esce niente.")
        return 0

    llm = GeminiTesto(cfg["gemini_testo"], avanz)
    avanz.inizia("Scelta", "Gemini sceglie le notizie vere")
    scelte = scegli(llm, candidati[:120], a.max)
    avanz.fatto("Scelta", f"{len(scelte)} da verificare")

    avanz.inizia("Verifica e scrittura", "regole di pubblicazione")
    uscite, oggi = [], dt.date.today().isoformat()
    for i, motivo in scelte:
        if len(uscite) >= a.max:
            break
        k, voce = candidati[i]
        rub = RUBRICHE[k]
        ver = verifica(cfg, avanz, rub, voce)
        ok, perche = regola_rispettata(k, ver)
        if ver.get("tecnico"):
            # Errore tecnico, non giudizio sulla notizia: si riprova la notte dopo.
            avanz.scrivi(f"   verifica non riuscita, riprovo domani: {voce['titolo'][:70]}")
            continue
        visti[k][chiave(voce["titolo"])] = {"titolo": voce["titolo"], "url": voce["url"], "visto": oggi,
                                            "esito": "pubblicata" if ok else f"scartata: {perche}"}
        if not ok:
            avanz.scrivi(f"   scartata ({rub['nome']}): {voce['titolo'][:70]} — {perche}")
            continue
        art = scrivi(llm, rub, voce, ver)
        d = ARCHIVIO / k / f"{oggi}_{slug(art['titolo'])}"
        d.mkdir(parents=True, exist_ok=True)
        n = len(list((ARCHIVIO / k).glob("*_*")))
        cfg_c = dict(cfg["copertina"])
        cfg_c["colori"] = rub["tavolozze"][n % len(rub["tavolozze"])]
        disegna(d / "copertina.jpg", d.name, [rub["temi"][n % len(rub["temi"])], art["titolo"]], cfg_c)
        (d / "articolo.html").write_text(art["html"], encoding="utf-8")
        meta = {"titolo": art["titolo"], "estratto": art["estratto"], "categoria": rub["categoria"],
                "tag": art.get("tag", [])[:6], "notizia": voce, "verifica": ver}
        (d / "articolo_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        uscite.append((rub["nome"], art["titolo"], d))
        avanz.scrivi(f"   ✔ {rub['nome']}: {art['titolo']}")
    avanz.fatto("Verifica e scrittura", f"{len(uscite)} articoli")

    avanz.inizia("Salvataggio", "archivio")
    for k in rubriche:
        (ARCHIVIO / k).mkdir(parents=True, exist_ok=True)
        (ARCHIVIO / k / "visti.json").write_text(json.dumps(visti[k], ensure_ascii=False, indent=2), encoding="utf-8")
    for nome, titolo, d in uscite:
        avanz.manda_file(d / "copertina.jpg", f"{nome}: «{titolo}»", "foto")
    avanz.fatto("Salvataggio", "pronto per il sito")
    if uscite:
        avanz.fine(f"{len(uscite)} articoli pronti. Il plugin del sito li pubblica al prossimo controllo.")
    else:
        avanz.fine("Nessuna notizia ha superato le regole di pubblicazione: stanotte non esce niente.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
