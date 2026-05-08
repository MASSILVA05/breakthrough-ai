"""Génère figures/nodes_vs_depth.png et figures/time_vs_depth.png à partir de benchmark_agents.csv."""
import csv
import matplotlib.pyplot as plt
import os

os.makedirs("figures", exist_ok=True)

data = {}
with open("benchmark_agents.csv", encoding="utf-8") as f:
    for row in csv.DictReader(f):
        agent = row["agent"]
        if agent not in data:
            data[agent] = {"depth": [], "time": [], "nodes": []}
        data[agent]["depth"].append(int(row["depth"]))
        data[agent]["time"].append(float(row["time_s"]))
        data[agent]["nodes"].append(int(row["nodes"]))

colors = {"Greedy": "tab:gray", "Minimax": "tab:red",
          "Alpha-Beta": "tab:blue", "Alpha-Beta+TT": "tab:green"}
markers = {"Greedy": "s", "Minimax": "o", "Alpha-Beta": "^", "Alpha-Beta+TT": "D"}

# === Graphe nœuds ===
fig, ax = plt.subplots(figsize=(8, 5.5))
for agent, d in data.items():
    ax.plot(d["depth"], d["nodes"],
            label=agent, color=colors.get(agent, "k"),
            marker=markers.get(agent, "o"), linewidth=2, markersize=8)
ax.set_yscale("log")
ax.set_xlabel("Profondeur de recherche", fontsize=12)
ax.set_ylabel("Nœuds explorés (échelle log)", fontsize=12)
ax.set_title("Nœuds explorés en fonction de la profondeur", fontsize=13)
ax.legend(loc="upper left", fontsize=10)
ax.grid(True, which="both", linestyle="--", alpha=0.4)
plt.tight_layout()
plt.savefig("figures/nodes_vs_depth.png", dpi=200, bbox_inches="tight")
print("✓ figures/nodes_vs_depth.png généré")
plt.close()

# === Graphe temps ===
fig, ax = plt.subplots(figsize=(8, 5.5))
for agent, d in data.items():
    ax.plot(d["depth"], d["time"],
            label=agent, color=colors.get(agent, "k"),
            marker=markers.get(agent, "o"), linewidth=2, markersize=8)
ax.set_yscale("log")
ax.set_xlabel("Profondeur de recherche", fontsize=12)
ax.set_ylabel("Temps de calcul (s, échelle log)", fontsize=12)
ax.set_title("Temps de calcul en fonction de la profondeur", fontsize=13)
ax.legend(loc="upper left", fontsize=10)
ax.grid(True, which="both", linestyle="--", alpha=0.4)
plt.tight_layout()
plt.savefig("figures/time_vs_depth.png", dpi=200, bbox_inches="tight")
print("figures/time_vs_depth.png généré")