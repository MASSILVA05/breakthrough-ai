"""Génère figures/pst_heatmap.png — visualisation de la PST."""
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LogNorm
import os

os.makedirs("figures", exist_ok=True)

pst_data = [
    [   0,   0,   0,   0,   0,   0,   0,   0],
    [   5,  10,  10,  10,  10,  10,  10,   5],
    [  10,  15,  20,  25,  25,  20,  15,  10],
    [  15,  25,  35,  40,  40,  35,  25,  15],
    [  20,  30,  45,  55,  55,  45,  30,  20],
    [  30,  45,  70,  90,  90,  70,  45,  30],
    [  50,  80, 120, 180, 180, 120,  80,  50],
    [1000,1000,1000,1000,1000,1000,1000,1000],
]
plot_data = np.array(pst_data[::-1])
labels = [str(i) for i in range(8, 0, -1)]
columns = [chr(65 + i) for i in range(8)]

fig, ax = plt.subplots(figsize=(10, 8))
im = ax.imshow(plot_data, cmap="YlGnBu", norm=LogNorm(vmin=1, vmax=1000), aspect="equal")

for i in range(8):
    for j in range(8):
        v = plot_data[i, j]
        if v > 0:
            color = "white" if v > 100 else "black"
            ax.text(j, i, f"{v}", ha="center", va="center", color=color, fontsize=10)

ax.set_xticks(range(8)); ax.set_xticklabels(columns)
ax.set_yticks(range(8)); ax.set_yticklabels(labels)
ax.set_xlabel("Colonnes", fontsize=12)
ax.set_ylabel("Rangs (vue Blancs)", fontsize=12)
ax.set_title("Visualisation de la Piece-Square Table (PST)", fontsize=14, pad=15)

cbar = plt.colorbar(im, ax=ax, label="Valeur stratégique")

plt.tight_layout()
plt.savefig("figures/pst_heatmap.png", dpi=200, bbox_inches="tight")
print("figures/pst_heatmap.png généré")