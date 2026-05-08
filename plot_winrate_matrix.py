"""Génère figures/winrate_matrix.png à partir de tournoi_resultats.csv."""
import csv
import numpy as np
import matplotlib.pyplot as plt
import os

os.makedirs("figures", exist_ok=True)

LEVELS = ["Facile", "Moyen", "Difficile", "Fort", "Expert"]
n_lvl = len(LEVELS)
matrix = np.full((n_lvl, n_lvl), np.nan)

with open("tournoi_resultats.csv", encoding="utf-8") as f:
    for row in csv.DictReader(f):
        a, b = row["IA_A"], row["IA_B"]
        wa, wb = int(row["A_wins"]), int(row["B_wins"])
        n = int(row["N_parties"])
        if a in LEVELS and b in LEVELS:
            i, j = LEVELS.index(a), LEVELS.index(b)
            matrix[i, j] = wa / n * 100
            matrix[j, i] = wb / n * 100

fig, ax = plt.subplots(figsize=(8, 7))
im = ax.imshow(matrix, cmap="RdYlGn", vmin=0, vmax=100, aspect="equal")

for i in range(n_lvl):
    for j in range(n_lvl):
        if i == j:
            ax.text(j, i, "—", ha="center", va="center", fontsize=14, color="black")
        elif not np.isnan(matrix[i, j]):
            v = matrix[i, j]
            color = "white" if (v < 25 or v > 75) else "black"
            ax.text(j, i, f"{v:.0f}%", ha="center", va="center",
                    fontsize=12, color=color, fontweight="bold")

ax.set_xticks(range(n_lvl)); ax.set_xticklabels(LEVELS, fontsize=11)
ax.set_yticks(range(n_lvl)); ax.set_yticklabels(LEVELS, fontsize=11)
ax.set_xlabel("Adversaire (B)", fontsize=12)
ax.set_ylabel("IA (A)", fontsize=12)
ax.set_title("Matrice des taux de victoire (% sur 50 parties)", fontsize=13, pad=15)

plt.colorbar(im, ax=ax, label="Taux de victoire (%)")
plt.tight_layout()
plt.savefig("figures/winrate_matrix.png", dpi=200, bbox_inches="tight")
print("figures/winrate_matrix.png généré")