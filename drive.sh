#!/usr/bin/env bash
# Copia la puntata su Google Drive, con la stessa logica della cartella locale:
#   AI Paper in Pillole/OGGI   la puntata di oggi, completa (wav compreso)
#   AI Paper in Pillole/OLD    una cartella per ogni puntata passata, senza wav
# Usa rclone con il collegamento "gdrive" (configurato nel segreto RCLONE_CONF).
set -euo pipefail
ORIGINE="${1:-uscita/OGGI}"
BASE="gdrive:${DRIVE_CARTELLA:-AI PAPER IN PILLOLE}"
NOME="${DRIVE_NOME:-$(basename "$(ls -d archivio/puntate/*/ | sort | tail -1)")}"


pulisci_oggi() {
  local VECCHI
  VECCHI=$(rclone lsf "$BASE/OGGI" --files-only --max-depth 1 --min-age 12h || true)
  if [ -n "$VECCHI" ]; then
    echo "File vecchi rimasti in OGGI, li sposto in OLD/_rimasti_indietro:"
    echo "$VECCHI"
    rclone move "$BASE/OGGI" "$BASE/OLD/_rimasti_indietro/$(date +%F)" --max-depth 1 --min-age 12h -v
  fi
}

if [ "${1:-}" = "--solo-pulizia" ]; then
  pulisci_oggi
  exit 0
fi

# 1. La puntata precedente passa da OGGI a OLD, senza il wav.
if PRIMA=$(rclone cat "$BASE/OGGI/nome_puntata.txt" 2>/dev/null) && [ -n "$PRIMA" ]; then
  if [ "$PRIMA" != "$NOME" ]; then
    echo "Archivio su Drive: $PRIMA → OLD (senza wav)"
    rclone delete "$BASE/OGGI" --include "*.wav"
    rclone move "$BASE/OGGI" "$BASE/OLD/$PRIMA" --exclude "nome_puntata.txt"
    rclone delete "$BASE/OGGI" --include "nome_puntata.txt"
  fi
fi

# 2. La puntata nuova in OGGI.
echo "Carico su Drive: $NOME"
rclone copy "$ORIGINE" "$BASE/OGGI" --exclude ".lavoro/**" --exclude "*.log" --stats-one-line --stats 10s -v
echo -n "$NOME" | rclone rcat "$BASE/OGGI/nome_puntata.txt"

# 3. Controllo finale: in OGGI devono restare solo i file di questa notte.
#    Google Drive permette due file con lo stesso nome; se una notte un file
#    resta doppio, lo spostamento in OLD ne lascia indietro uno. Tutto ciò che
#    in OGGI ha più di 12 ore va in OLD/_rimasti_indietro (niente viene cancellato).
pulisci_oggi
echo "Drive aggiornato."
