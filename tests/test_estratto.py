"""Prova del riassunto della home page (estratto).

L'estratto una volta erano le prime due frasi dell'articolo: chi apriva
l'articolo le rileggeva. Ora lo scrive il modello, con queste garanzie:
- se il modello risponde bene, l'estratto è suo e non copia l'apertura;
- se il modello risponde male (vuoto, corto, errore), si torna al vecchio
  metodo, senza fermare la puntata;
- la lunghezza resta entro i limiti della home page.
"""
import re
import unittest

from kit import testi
from kit.llm import ErroreModello, Finto
from kit.util import carica_lingua, conta_parole

LINGUA = carica_lingua("it")
CFG_A = {"estratto_parole_max": 35, "estratto_caratteri_max": 260}

SCHEDA = {
    "nome_breve": "OneStreamer",
    "problema": "I modelli per video in streaming dimenticano il passato o esauriscono la memoria.",
    "idea": "Sostituire i ricordi visivi con appunti scritti.",
    "come_funziona": ["Guarda il video a finestra.", "Annota i fatti.", "Risponde quando serve."],
    "risultati": [{"fatto": "Usa meno memoria", "numero": "60%", "prima": "", "scala": "",
                   "in_pratica": "la batteria dura di più"}],
    "limiti": ["Provato quasi solo su test costruiti dagli autori."],
    "esempio_concreto": "Occhiali smart che ricordano dove hai messo le chiavi.",
    "perche_ti_riguarda": "Assistenti portatili che capiscono video lunghi senza rallentare.",
    "gancio": "Dove hai lasciato le chiavi?",
    "termini": [{"termine": "LLM", "tipo": "sigla", "espansione_inglese": "Large Language Model",
                 "significato": "grande modello linguistico", "spiegazione": "grande modello linguistico",
                 "usa": "spiegazione", "pronuncia": "elle elle emme"}],
    "hashtag": ["AI"],
}

# L'apertura tipica di un articolo: le frasi che una volta finivano in home.
ARTICOLO = (
    "Mille volte vi sarà capitato di rovistare in tutta la casa cercando le chiavi.\n\n"
    "I modelli di AI che guardano un video in diretta hanno lo stesso problema: "
    "appena qualcosa esce dall'inquadratura, per loro è come se non fosse mai esistito.\n\n"
    "## L'idea\n\nGli occhiali intelligenti prendono appunti."
)

TEASER = ("C'è chi cerca le chiavi e c'è chi cerca un ricordo perso in un video. "
          "Un sistema di AI impara a prendersi appunti invece di ricordare tutto.")


class AvanzFinto:
    def __init__(self):
        self.avvisi = []

    def vivo(self, testo):
        pass

    def avviso(self, testo):
        self.avvisi.append(testo)


class LlmFinto:
    """Registra le richieste e risponde come gli si dice (o alza un errore)."""

    troncato = False

    def __init__(self, risposta):
        self.risposta = risposta
        self.richieste = []

    def chat(self, sistema, utente, compito, schema=None, temperatura=None, max_token=4096):
        self.richieste.append((sistema, utente))
        if isinstance(self.risposta, Exception):
            raise self.risposta
        return self.risposta


class EstrattoHomeTest(unittest.TestCase):
    def _apertura(self):
        return " ".join(re.split(r"(?<=[.!?])\s+", testi._primo_paragrafo(ARTICOLO))[:2])

    def test_il_modello_scrive_l_estratto(self):
        llm = LlmFinto(TEASER)
        e = testi.estratto_home(llm, LINGUA, SCHEDA, "Titolo: sottotitolo", ARTICOLO, CFG_A)
        self.assertEqual(e, TEASER)

    def test_il_prompt_conosce_titolo_e_apertura(self):
        llm = LlmFinto(TEASER)
        testi.estratto_home(llm, LINGUA, SCHEDA, "Titolo: sottotitolo", ARTICOLO, CFG_A)
        sistema, utente = llm.richieste[0]
        self.assertIn("Titolo: sottotitolo", utente)
        self.assertIn("Mille volte vi sarà capitato", utente)   # l'apertura da non copiare
        self.assertIn("chiavi", utente)

    def test_risposta_vuota_torna_all_apertura(self):
        llm = LlmFinto("   ")
        avanz = AvanzFinto()
        e = testi.estratto_home(llm, LINGUA, SCHEDA, "T", ARTICOLO, CFG_A, avanz)
        self.assertEqual(e, self._apertura())
        self.assertTrue(avanz.avvisi)

    def test_errore_del_modello_torna_all_apertura(self):
        llm = LlmFinto(ErroreModello("Ollama non risponde"))
        e = testi.estratto_home(llm, LINGUA, SCHEDA, "T", ARTICOLO, CFG_A, AvanzFinto())
        self.assertEqual(e, self._apertura())

    def test_risposta_lunga_resta_nei_limiti(self):
        lunga = " ".join(f"Questa è la frase numero {i} e dice qualcosa di interessante." for i in range(8))
        e = testi.estratto_home(LlmFinto(lunga), LINGUA, SCHEDA, "T", ARTICOLO, CFG_A)
        self.assertTrue(0 < len(e) <= CFG_A["estratto_caratteri_max"])
        self.assertLessEqual(conta_parole(e), CFG_A["estratto_parole_max"])

    def test_virgolette_e_grassetto_via(self):
        llm = LlmFinto('**"Guarda caso:** *un estratto* con ornamenti."')
        e = testi.estratto_home(llm, LINGUA, SCHEDA, "T", ARTICOLO, CFG_A)
        self.assertFalse("**" in e or "*" in e)
        self.assertFalse(e.startswith('"'))

    def test_il_motore_finto_conosce_il_comando(self):
        llm = Finto(AvanzFinto(), LINGUA)
        e = testi.estratto_home(llm, LINGUA, SCHEDA, "T", ARTICOLO, CFG_A)
        self.assertTrue(len(e) > 40)
        self.assertNotEqual(e, self._apertura())


if __name__ == "__main__":
    unittest.main()
