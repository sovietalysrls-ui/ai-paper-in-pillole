#!/usr/bin/env python3
"""Provini per la voce di Carlo: la stessa battuta letta da diverse voci maschili
di Gemini, mandate su Telegram per scegliere. Non tocca le puntate."""
import copy, subprocess, sys
from kit.avvisi import Avanzamento
from kit.gemini import GeminiVoce
from kit.util import RADICE, carica_config, carica_lingua, carica_segreti

VOCI = ["Puck", "Charon", "Orus", "Iapetus", "Algenib", "Alnilam", "Schedar", "Sadaltager"]
TESTO = ("È un po' come un disco rotto che continua a ripetere sempre lo stesso secondo di musica. "
         "Ma allora, Arianna, quanto costa davvero sistemarlo?")

def main():
    carica_segreti()
    cartella = RADICE / "provini_carlo"; cartella.mkdir(exist_ok=True)
    cfg = carica_config(cloud=True); lingua = carica_lingua("it")
    avanz = Avanzamento(["Provini"], cartella / "provini.log", telegram_attivo=True,
                        intestazione="🎙 Provini per la voce di Carlo")
    fatti = 0
    for n, voce in enumerate(VOCI, 1):
        c = copy.deepcopy(cfg["gemini_voce"]); c["voci"]["CARLO"] = voce
        try:
            audio = GeminiVoce(c, lingua, avanz).blocco([("CARLO", TESTO)])
        except Exception as e:
            avanz.avviso(f"{voce}: non riuscito ({e})"); continue
        wav = cartella / f"{n}_{voce}.wav"; wav.write_bytes(audio)
        mp3 = wav.with_suffix(".mp3")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(wav), "-b:a", "128k", str(mp3)], check=True)
        avanz.manda_file(mp3, f"Provino {n}: {voce}" + (" (quella di adesso)" if voce == "Puck" else ""), "audio")
        fatti += 1
    avanz.fine(f"{fatti} provini pronti. Dimmi il numero che preferisci.")
    return 0 if fatti else 1

if __name__ == "__main__":
    sys.exit(main())
