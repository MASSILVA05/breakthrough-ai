"""
benchmark_agents.py — Comparaison empirique des 4 algorithmes :
Greedy, Minimax pur, Alpha-Beta, Alpha-Beta + TT.
Usage : python3 benchmark_agents.py
"""
import time
import csv
from breakthrough import (
    Board, GreedyAgent, MinimaxAgent, AlphaBetaAgent, AlphaBetaTTAgent, WHITE
)


def benchmark():
    results = []
    depths = [1, 2, 3, 4, 5, 6]

    print(f"\n{'Agent':<18} {'Profondeur':>11} {'Temps (s)':>11} {'Nœuds':>14}")
    print("-" * 60)

    # Greedy : profondeur 1 seulement
    board = Board()
    agent = GreedyAgent()
    t0 = time.perf_counter()
    agent.get_best_move(board, WHITE)
    dt = time.perf_counter() - t0
    print(f"{'Greedy':<18} {1:>11} {dt:>11.4f} {agent.nodes_visited:>14,}")
    results.append({"agent": "Greedy", "depth": 1,
                    "time_s": round(dt, 4), "nodes": agent.nodes_visited})

    # Les autres agents à profondeurs croissantes
    for depth in depths:
        for name, AgentClass in [("Minimax", MinimaxAgent),
                                  ("Alpha-Beta", AlphaBetaAgent),
                                  ("Alpha-Beta+TT", AlphaBetaTTAgent)]:
            # Au-delà de profondeur 4, Minimax pur devient prohibitif
            if name == "Minimax" and depth > 4:
                continue
            board = Board()
            agent = AgentClass(depth=depth)
            t0 = time.perf_counter()
            agent.get_best_move(board, WHITE)
            dt = time.perf_counter() - t0
            print(f"{name:<18} {depth:>11} {dt:>11.4f} {agent.nodes_visited:>14,}")
            results.append({"agent": name, "depth": depth,
                            "time_s": round(dt, 4), "nodes": agent.nodes_visited})

    with open("benchmark_agents.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["agent", "depth", "time_s", "nodes"])
        w.writeheader()
        w.writerows(results)
    print("\n✓ Résultats exportés → benchmark_agents.csv")


if __name__ == "__main__":
    benchmark()