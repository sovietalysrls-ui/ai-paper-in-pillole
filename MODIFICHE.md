# Il riassunto della home page, scritto dal modello

## Il problema

L'estratto WordPress (il riassunto che si vede in home page accanto al titolo)
veniva calcolato in `kit/testi.py` prendendo **le prime due frasi del primo
paragrafo dell'articolo**. Risultato: chi apriva l'articolo si ritrovava davanti,
cerchiato in rosso, lo stesso testo che aveva appena letto in home.

## La modifica

Ora l'estratto lo **scrive il modello** in un passaggio dedicato: un teaser di
due o tre frasi che incuriosisca il lettore, con l'istruzione esplicita di
*non* copiare l'apertura dell'articolo e di non rivelare i risultati.
Il tutto gira in automatico nella catena notturna, come il resto.

Sicurezze (la puntata non si ferma mai per tre righe):
- se il modello risponde vuoto, troppo corto o va in errore, si torna al
  vecchio metodo (le prime due frasi) e arriva un avviso, come già succede
  per gli altri controlli;
- la lunghezza resta entro i limiti della home: si tengono solo le frasi
  che stanno nei limiti (35 parole, 260 caratteri, regolabili in config.yaml);
- la risposta viene ripulita da markdown, virgolette, etichette e titoli.

## File toccati

| File | Cosa |
|---|---|
| `kit/testi.py` | nuova funzione `estratto_home()` (+ helper `_apertura_articolo`, `_ripulisci_estratto`); `articolo()` ora la usa |
| `lingue/it/prompt/estratto.md` | **nuovo** prompt del riassunto, stesso formato degli altri (ruolo / ---UTENTE--- / variabili $titolo $scheda $apertura $vietate) |
| `pipeline.py` | passa a `articolo()` anche il titolo del sito (nome: sottotitolo), così il riassunto non lo ripete |
| `kit/llm.py` | il motore `Finto` conosce il nuovo compito `estratto` |
| `config.yaml` | sotto `articolo:` i nuovi limiti `estratto_parole_max` e `estratto_caratteri_max` |
| `tests/test_estratto.py` | **nuovo**: 7 test (teaser del modello, prompt completo, fallback su vuoto/errore, limiti, pulizia, motore finto) |
| `prova_estratto.py` | **nuovo** script di prova, vedi sotto |

Niente altro cambia: il plugin del sito (`sito/aipp-importa`), WordPress,
la mail di riserva e Telegram continuano a leggere `articolo_meta.json`
così com'è. Il campo `estratto` è semplicemente migliore.

## Come provarlo senza toccare il sistema

`prova_estratto.py` non pubblica niente e non modifica nessun file:
rifa l'estratto di puntate già in archivio e mostra il confronto.

```bash
# la puntata più recente, con il tuo Ollama (qwen3.5:9b)
python prova_estratto.py

# le ultime 5 puntate, per farsi un'idea del rendimento
python prova_estratto.py --numeri 5

# una puntata precisa
python prova_estratto.py archivio/puntate/2026-10-03_050_onestreamer

# senza modello (collaudo del collegamento)
python prova_estratto.py --finto
```

I test automatici (funzionano anche senza Ollama acceso):

```bash
python -m unittest tests.test_estratto
```

Consiglio: provare `--numeri 10` una sera e guardare i riassunti con calma.
Se piacciono, si manda in produzione così com'è. Per tornare indietro basta
ripristinare `kit/testi.py`, `pipeline.py`, `kit/llm.py` e `config.yaml`
(`git checkout -- kit/testi.py pipeline.py kit/llm.py config.yaml`) e
cancellare i tre file nuovi: il vecchio comportamento torna da solo.

## Nota

Il costo in più per puntata è una sola richiesta al modello, con poco più
della scheda dei fatti in ingresso e 200 token in uscita: con Ollama locale
sono pochi secondi; anche nel profilo cloud (Gemini) è una richiesta leggera,
in linea con quelle che già fa per titolo e descrizione.
