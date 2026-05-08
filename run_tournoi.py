"""
Script standalone pour le tournoi complet.
Lance avec : python3 run_tournoi.py
Exporte automatiquement tournoi_resultats.csv à la fin.
"""

from breakthrough import tournoi_complet, export_csv
import datetime
import sys

print(f"Démarrage : {datetime.datetime.now()}", flush=True)
sys.stdout.flush()

all_stats = tournoi_complet(n=50, verbose=True)

print(f"Fin : {datetime.datetime.now()}", flush=True)
export_csv("tournoi_resultats.csv", all_stats)
print("\n✓ CSV exporté.", flush=True)
