"""
Breakthrough — IA avec Minimax + alpha-bêta + heuristiques avancées.

Corrections par rapport à la version initiale :
  C1. Quiescence respecte le timeout (cutoff propre via self.timed_out)
  C2. Iterative deepening protégé : on ne met à jour best_move que si
      l'itération s'est terminée (pas de coup partiel/corrompu).
  C3. Flag de la TT corrigé dans la branche min (alpha_orig / beta_orig)
  C4. play_move détecte le cas "adversaire sans coup légal" → victoire
  R1. ZobristHasher utilise son propre random.Random (plus de pollution
      du module global par random.seed dans les tournois)
  R2. TranspositionTable : remplacement depth-preferred + always-replace
  R3. killer_moves se redimensionne automatiquement
  P1. Hash Zobrist incrémental maintenu par Board (≈O(1) au lieu de O(64))
  Q1. Constantes d'évaluation regroupées
  Q2. 'phase' réellement utilisée (booster runners en finale)
  T1. Tests unitaires fournis dans test_breakthrough.py
"""

try:
    import tkinter as tk
    from tkinter import messagebox, filedialog
    HAS_TKINTER = True
except ImportError:
    HAS_TKINTER = False
import random
import time
import datetime
import math
import csv

# --- CONSTANTES GLOBALES ---
BOARD_SIZE = 8
WHITE = 1
BLACK = 2
EMPTY = 0

# Couleurs GUI
COLOR_LIGHT = "#ebecd0"
COLOR_DARK = "#779556"
COLOR_HIGHLIGHT = "#f6f669"
COLOR_PIECE_WHITE = "#ffffff"
COLOR_PIECE_BLACK = "#303030"
COLOR_PIECE_OUTLINE = "#000000"

# Difficultés
EASY   = "Facile"
MEDIUM = "Moyen"
HARD   = "Difficile"
STRONG = "Fort"
EXPERT = "Expert"

# Flags TT
TT_EXACT = 0
TT_UPPER = 1   # score <= alpha (fail-low)
TT_LOWER = 2   # score >= beta  (fail-high)

MAX_PLY = 256


# =============================================================
# ZOBRIST HASHER  (R1 — random local pour éviter la pollution globale)
# =============================================================
class ZobristHasher:
    def __init__(self, seed=None):
        rng = random.Random(seed)
        # 64 cases × 3 valeurs (EMPTY=0, WHITE=1, BLACK=2)
        self.table = [[rng.getrandbits(64) for _ in range(3)] for _ in range(64)]
        self.side_to_move = rng.getrandbits(64)

    def compute_hash(self, board_array, turn):
        """Calcul complet (utilisé une seule fois à l'init / pour validation)."""
        h = 0
        for i in range(64):
            piece = board_array[i]
            if piece != EMPTY:
                h ^= self.table[i][piece]
        if turn == BLACK:
            h ^= self.side_to_move
        return h


# =============================================================
# TRANSPOSITION TABLE  (R2 — depth-preferred replacement)
# =============================================================
class TranspositionTable:
    def __init__(self, size=200_000):
        self.table = {}
        self.max_size = size

    def store(self, hash_val, depth, score, flag, best_move):
        existing = self.table.get(hash_val)
        if existing is not None and existing['depth'] > depth:
            return  # on garde l'entrée plus profonde
        if len(self.table) >= self.max_size and existing is None:
            # éviction simple (FIFO) seulement si pas déjà présent
            self.table.pop(next(iter(self.table)))
        self.table[hash_val] = {
            'depth': depth,
            'score': score,
            'flag': flag,
            'best_move': best_move,
        }

    def lookup(self, hash_val):
        return self.table.get(hash_val)

    def clear(self):
        self.table.clear()


# =============================================================
# BOARD  (P1 — hash Zobrist maintenu de façon incrémentale)
# =============================================================
class Board:
    # hasher partagé entre toutes les instances (les valeurs aléatoires
    # peuvent être identiques pour toutes les Board sans souci)
    _shared_hasher = ZobristHasher(seed=0xBADC0FFEE)

    def __init__(self, hasher=None):
        self.hasher = hasher or Board._shared_hasher
        self.board = [EMPTY] * 64
        self.hash = 0
        self.turn = WHITE  # côté au trait (utilisé pour le hash)
        self.reset()

    def reset(self):
        self.board = [EMPTY] * 64
        for i in range(16):
            self.board[i] = WHITE
        for i in range(48, 64):
            self.board[i] = BLACK
        self.turn = WHITE
        self.hash = self.hasher.compute_hash(self.board, self.turn)

    def get_piece(self, r, c):
        if 0 <= r < 8 and 0 <= c < 8:
            return self.board[r * 8 + c]
        return None

    def set_piece(self, r, c, piece):
        # Note : utilisé uniquement pour setup manuel/tests.
        # Recalcule le hash complet pour éviter d'accumuler des erreurs.
        self.board[r * 8 + c] = piece
        self.hash = self.hasher.compute_hash(self.board, self.turn)

    def set_turn(self, turn):
        if turn != self.turn:
            self.hash ^= self.hasher.side_to_move
            self.turn = turn

    def get_legal_moves(self, player):
        moves = []
        direction = 1 if player == WHITE else -1
        get = self.get_piece
        for r in range(8):
            for c in range(8):
                if get(r, c) == player:
                    target_r = r + direction
                    if 0 <= target_r < 8:
                        if get(target_r, c) == EMPTY:
                            moves.append(((r, c), (target_r, c)))
                        for dc in (-1, 1):
                            target_c = c + dc
                            if 0 <= target_c < 8:
                                tp = get(target_r, target_c)
                                if tp != player:
                                    moves.append(((r, c), (target_r, target_c)))
        return moves

    def apply_move(self, move):
        """Applique le coup ET met à jour le hash incrémentalement."""
        (r1, c1), (r2, c2) = move
        idx1 = r1 * 8 + c1
        idx2 = r2 * 8 + c2
        piece = self.board[idx1]
        captured = self.board[idx2]
        h = self.hash
        T = self.hasher.table
        # retirer le pion de sa case d'origine
        h ^= T[idx1][piece]
        # retirer une éventuelle capture
        if captured != EMPTY:
            h ^= T[idx2][captured]
        # placer le pion sur la destination
        h ^= T[idx2][piece]
        # changer le trait
        h ^= self.hasher.side_to_move
        self.hash = h
        self.board[idx1] = EMPTY
        self.board[idx2] = piece
        self.turn = BLACK if self.turn == WHITE else WHITE
        return captured

    def undo_move(self, move, captured):
        """Annule le coup ET restaure le hash."""
        (r1, c1), (r2, c2) = move
        idx1 = r1 * 8 + c1
        idx2 = r2 * 8 + c2
        piece = self.board[idx2]
        h = self.hash
        T = self.hasher.table
        h ^= T[idx2][piece]
        if captured != EMPTY:
            h ^= T[idx2][captured]
        h ^= T[idx1][piece]
        h ^= self.hasher.side_to_move
        self.hash = h
        self.board[idx1] = piece
        self.board[idx2] = captured
        self.turn = BLACK if self.turn == WHITE else WHITE

    def is_win(self, player):
        """Vrai si `player` a gagné. Vérifie percée puis élimination."""
        target_rank = 7 if player == WHITE else 0
        for c in range(8):
            if self.get_piece(target_rank, c) == player:
                return True, "Percée"
        opponent = BLACK if player == WHITE else WHITE
        for i in range(64):
            if self.board[i] == opponent:
                return False, ""
        return True, "Élimination"


# =============================================================
# CONSTANTES D'ÉVALUATION  (Q1)
# =============================================================
PST = [
    [   0,   0,   0,   0,   0,   0,   0,   0],
    [   5,  10,  10,  10,  10,  10,  10,   5],
    [  10,  15,  20,  25,  25,  20,  15,  10],
    [  15,  25,  35,  40,  40,  35,  25,  15],
    [  20,  30,  45,  55,  55,  45,  30,  20],
    [  30,  45,  70,  90,  90,  70,  45,  30],
    [  50,  80, 120, 180, 180, 120,  80,  50],
    [1000,1000,1000,1000,1000,1000,1000,1000],
]
PROXIMITY = [0, 10, 30, 80, 200, 600, 2000, 10000]

# Récompense pour atteindre la ligne adverse à N coups de distance
RUN_BONUS_ME  = {1: 2200, 2: 900,  3: 320,  4: 130, 5: 50}
RUN_PENALTY_OPP = {1: 3500, 2: 1800, 3: 650,  4: 220, 5: 80}

WIN_SCORE = 1_000_000


# =============================================================
# EVALUATOR ORIGINAL  (Easy / Medium / Hard)
# =============================================================
class Evaluator:
    def __init__(self):
        self.WEIGHTS = {
            'win': WIN_SCORE,
            'material': 200,
            'protected': 25,
            'passed': 60,
            'mobility': 10,
            'center': 15,
            'defensive_wall': 40,
            'blocked_penalty': -20,
        }

    def evaluate(self, board_obj, player, phase):
        opponent = BLACK if player == WHITE else WHITE
        win, _ = board_obj.is_win(player)
        if win: return self.WEIGHTS['win']
        win, _ = board_obj.is_win(opponent)
        if win: return -self.WEIGHTS['win']
        return (self.evaluate_side(board_obj, player, phase)
                - self.evaluate_side(board_obj, opponent, phase))

    def evaluate_side(self, board_obj, player, phase):
        side_score = 0
        direction  = 1 if player == WHITE else -1
        base_rank  = 0 if player == WHITE else 7
        pawn_count = 0
        pieces_pos = []

        for r in range(8):
            for c in range(8):
                piece = board_obj.get_piece(r, c)
                if piece == player:
                    pawn_count += 1
                    dist = abs(r - base_rank)
                    pieces_pos.append((r, c))
                    pst_r = r if player == WHITE else 7 - r
                    side_score += PST[pst_r][c]
                    side_score += PROXIMITY[dist]
                    target_r = r + direction
                    if 0 <= target_r < 8:
                        if board_obj.get_piece(target_r, c) == player:
                            side_score += self.WEIGHTS['blocked_penalty']

        side_score += pawn_count * self.WEIGHTS['material']

        for r, c in pieces_pos:
            prev_r = r - direction
            if 0 <= prev_r < 8:
                for dc in (-1, 1):
                    prev_c = c + dc
                    if 0 <= prev_c < 8:
                        if board_obj.get_piece(prev_r, prev_c) == player:
                            side_score += self.WEIGHTS['protected']
            if 0 <= c + 1 < 8 and board_obj.get_piece(r, c + 1) == player:
                side_score += self.WEIGHTS['defensive_wall']

        for r, c in pieces_pos:
            if self.is_passed_pawn(board_obj, r, c, player):
                dist = abs(r - base_rank)
                side_score += (dist + 1) * self.WEIGHTS['passed']

        return side_score

    def is_passed_pawn(self, board_obj, r, c, player):
        direction = 1 if player == WHITE else -1
        opponent  = BLACK if player == WHITE else WHITE
        curr_r    = r + direction
        while 0 <= curr_r < 8:
            for dc in (-1, 0, 1):
                check_c = c + dc
                if 0 <= check_c < 8:
                    if board_obj.get_piece(curr_r, check_c) == opponent:
                        return False
            curr_r += direction
        return True


# =============================================================
# HEURISTIQUES STRONG / EXPERT
# =============================================================
def _dir(player):
    return 1 if player == WHITE else -1


def _min_run_distance(board_obj, r, c, player):
    """BFS : nombre min de coups pour atteindre la ligne adverse."""
    if board_obj.get_piece(r, c) != player:
        return None
    goal = 7 if player == WHITE else 0
    if r == goal:
        return 0
    opp   = BLACK if player == WHITE else WHITE
    d     = _dir(player)
    queue = [(r, c, 0)]
    seen  = {(r, c)}
    head  = 0
    while head < len(queue):
        cr, cc, dist = queue[head]; head += 1
        nr = cr + d
        if not (0 <= nr < 8):
            continue
        for dc in (0, -1, 1):
            nc = cc + dc
            if not (0 <= nc < 8):
                continue
            cell = board_obj.get_piece(nr, nc)
            if cell == player:
                continue
            if cell == opp:
                if dc == 0:
                    continue
                if nr == goal:
                    return dist + 1
                continue
            if nr == goal:
                return dist + 1
            state = (nr, nc)
            if state not in seen:
                seen.add(state)
                queue.append((nr, nc, dist + 1))
    return None


def _best_run(board_obj, player, max_d=8):
    best = None
    for r in range(8):
        for c in range(8):
            if board_obj.get_piece(r, c) != player:
                continue
            raw = r if player == WHITE else (7 - r)
            if raw > max_d:
                continue
            rd = _min_run_distance(board_obj, r, c, player)
            if rd is not None and (best is None or rd < best):
                best = rd
    return best


def _count_runners(board_obj, player, max_d=3):
    count = 0
    for r in range(8):
        for c in range(8):
            if board_obj.get_piece(r, c) != player:
                continue
            raw = r if player == WHITE else (7 - r)
            if raw > max_d + 2:
                continue
            rd = _min_run_distance(board_obj, r, c, player)
            if rd is not None and rd <= max_d:
                count += 1
    return count


def _count_advanced(board_obj, player):
    count = 0
    for r in range(8):
        for c in range(8):
            if board_obj.get_piece(r, c) != player:
                continue
            adv = r if player == WHITE else (7 - r)
            if adv >= 4:
                count += 1
    return count


def _defenders_behind(board_obj, r, c, player):
    rear = r - _dir(player)
    if not (0 <= rear < 8):
        return 0
    count = 0
    if c > 0 and board_obj.get_piece(rear, c-1) == player: count += 1
    if c < 7 and board_obj.get_piece(rear, c+1) == player: count += 1
    return count


def _is_hanging(board_obj, r, c, player):
    if board_obj.get_piece(r, c) != player:
        return False
    if _defenders_behind(board_obj, r, c, player) > 0:
        return False
    if ((c > 0 and board_obj.get_piece(r, c-1) == player) or
            (c < 7 and board_obj.get_piece(r, c+1) == player)):
        return False
    opp   = BLACK if player == WHITE else WHITE
    src_r = r - _dir(opp)
    if not (0 <= src_r < 8):
        return False
    return ((c > 0 and board_obj.get_piece(src_r, c-1) == opp) or
            (c < 7 and board_obj.get_piece(src_r, c+1) == opp))


def _race_score_v2(board_obj, player):
    opp      = BLACK if player == WHITE else WHITE
    my_best  = _best_run(board_obj, player)
    opp_best = _best_run(board_obj, opp)

    if my_best is None and opp_best is None: return 0
    if my_best == 1:   return 15000
    if opp_best == 1:  return -15000

    if my_best is None:
        if opp_best == 2: return -5500
        if opp_best == 3: return -2000
        return -500
    if opp_best is None:
        if my_best == 2: return 5000
        if my_best == 3: return 1800
        return 420

    eff = (opp_best - my_best) + 0.5
    if eff >= 2:   return int(4500 + 800 * eff)
    if eff >  0:   return int(2200 + 1000 * eff)
    if eff == 0:   return 800
    if eff > -1:   return int(-2500 + 1000 * eff)
    return int(-5000 + 600 * eff)


def _multi_threat_penalty(board_obj, player):
    opp     = BLACK if player == WHITE else WHITE
    threats = []
    for r in range(8):
        for c in range(8):
            if board_obj.get_piece(r, c) != opp:
                continue
            rd = _min_run_distance(board_obj, r, c, opp)
            if rd is not None and rd <= 5:
                threats.append(rd)
    if len(threats) < 2:
        return 0
    threats.sort()
    penalty = 0
    weights = [1.0, 3.0, 5.0, 7.0]
    for k, d in enumerate(threats[:4]):
        w = weights[k]
        if d == 1:   penalty += int(10000 * w)
        elif d == 2: penalty += int(4000  * w)
        elif d == 3: penalty += int(1200  * w)
        elif d == 4: penalty += int(300   * w)
        elif d == 5: penalty += int(80    * w)
    return penalty


def _wing_runner_bonus(board_obj, player):
    bonus = 0
    for r in range(8):
        for c in (0, 7):
            if board_obj.get_piece(r, c) != player:
                continue
            rd = _min_run_distance(board_obj, r, c, player)
            if rd is not None:
                if rd == 1:   bonus += 2400
                elif rd == 2: bonus += 900
                elif rd == 3: bonus += 280
    return bonus


def _pawn_structure_score(board_obj, player):
    score = 0
    opp   = BLACK if player == WHITE else WHITE
    d     = _dir(player)
    for r in range(8):
        for c in range(8):
            if board_obj.get_piece(r, c) != player:
                continue
            adv     = r if player == WHITE else (7 - r)
            rear_r  = r - d
            front_r = r + d
            protected = (0 <= rear_r < 8 and
                         ((c > 0 and board_obj.get_piece(rear_r, c-1) == player) or
                          (c < 7 and board_obj.get_piece(rear_r, c+1) == player)))
            phalanx   = ((c > 0 and board_obj.get_piece(r, c-1) == player) or
                         (c < 7 and board_obj.get_piece(r, c+1) == player))
            if protected:
                score += 18 + 8 * adv
            if phalanx:
                score += 8
            if adv >= 3 and not protected:
                score -= 24 + 10 * adv
                if not phalanx:
                    score -= 14
            if not protected and 0 <= front_r < 8:
                if (board_obj.get_piece(front_r, c) == opp or
                    (c > 0 and board_obj.get_piece(front_r, c-1) == opp) or
                    (c < 7 and board_obj.get_piece(front_r, c+1) == opp)):
                    score -= 18
            rd = _min_run_distance(board_obj, r, c, player)
            if rd is not None and protected:
                if rd <= 2: score += 250
                elif rd == 3: score += 90
    return score


def eval_strong_v2(board_obj, player, phase=None):
    """Heuristique forte. Q2 : phase utilisée pour booster runners en finale."""
    opp = BLACK if player == WHITE else WHITE
    win, _ = board_obj.is_win(player)
    if win:  return WIN_SCORE
    win, _ = board_obj.is_win(opp)
    if win:  return -WIN_SCORE

    score = 0
    d_me  = _dir(player)
    # Q2 : multiplicateur runners ↑ en endgame
    run_mul = 1.25 if phase == "END" else 1.0

    for r in range(8):
        for c in range(8):
            cell = board_obj.get_piece(r, c)
            if cell == EMPTY:
                continue

            if cell == player:
                adv   = r if player == WHITE else (7 - r)
                pst_r = r if player == WHITE else (7 - r)
                score += 200 + PST[pst_r][c] + PROXIMITY[adv]

                defs = _defenders_behind(board_obj, r, c, player)
                if defs == 2:   score += 60 + 12 * adv
                elif defs == 1: score += 28 +  6 * adv

                if adv >= 3 and defs == 0:
                    score -= 80 + 20 * adv
                    nf = r + d_me
                    if 0 <= nf < 8:
                        if (board_obj.get_piece(nf, c) == opp or
                            (c > 0 and board_obj.get_piece(nf, c-1) == opp) or
                            (c < 7 and board_obj.get_piece(nf, c+1) == opp)):
                            score -= 60

                if c > 0 and board_obj.get_piece(r, c-1) == player: score += 5
                if c < 7 and board_obj.get_piece(r, c+1) == player: score += 5

                if adv <= 6:
                    rd = _min_run_distance(board_obj, r, c, player)
                    if rd is not None:
                        bonus = RUN_BONUS_ME.get(rd, RUN_BONUS_ME[5])
                        score += int(bonus * run_mul)
                    if _is_hanging(board_obj, r, c, player):
                        edge = 1.35 if c in (0, 7) else 1.0
                        score -= int((190 + 45 * adv) * edge)
                        if rd is not None and rd <= 3:
                            score -= int((240 - 50 * rd) * edge)

            else:
                adv_o = r if opp == WHITE else (7 - r)
                pst_o = r if opp == WHITE else (7 - r)
                score -= 200 + PST[pst_o][c] + PROXIMITY[adv_o]

                if adv_o <= 6:
                    rd_o = _min_run_distance(board_obj, r, c, opp)
                    if rd_o is not None:
                        sup  = 1.0 + 0.25 * _defenders_behind(board_obj, r, c, opp)
                        edge = (1.8 if c in (0, 7) else 1.0) * sup
                        pen  = RUN_PENALTY_OPP.get(rd_o, RUN_PENALTY_OPP[5])
                        score -= int(pen * edge * run_mul)
                    if _is_hanging(board_obj, r, c, opp):
                        edge = 1.25 if c in (0, 7) else 1.0
                        score += int((150 + 40 * adv_o) * edge)

    score -= _multi_threat_penalty(board_obj, player)
    score += _wing_runner_bonus(board_obj, player)
    score -= _wing_runner_bonus(board_obj, opp)
    score += _race_score_v2(board_obj, player)
    return score


def eval_expert_v2(board_obj, player, phase=None):
    opp = BLACK if player == WHITE else WHITE
    win, _ = board_obj.is_win(player)
    if win:  return WIN_SCORE
    win, _ = board_obj.is_win(opp)
    if win:  return -WIN_SCORE

    score = eval_strong_v2(board_obj, player, phase)

    score += 3 * len(board_obj.get_legal_moves(player))
    score -= 3 * len(board_obj.get_legal_moves(opp))

    score += _pawn_structure_score(board_obj, player)
    score -= _pawn_structure_score(board_obj, opp)

    for pl, sign in ((player, -1), (opp, +1)):
        for r in range(8):
            for c in range(8):
                if board_obj.get_piece(r, c) != pl:
                    continue
                adv = r if pl == WHITE else (7 - r)
                if adv < 2 or not _is_hanging(board_obj, r, c, pl):
                    continue
                edge    = 1.35 if c in (0, 7) else 1.0
                penalty = int((150 + 45 * adv) * edge)
                rd      = _min_run_distance(board_obj, r, c, pl)
                if rd is not None and rd <= 3:
                    penalty += int((260 - 60 * rd) * edge)
                score += sign * penalty

    score += 220 * _count_advanced(board_obj, player)
    score -= 280 * _count_advanced(board_obj, opp)

    my_run  = _best_run(board_obj, player, max_d=6)
    opp_run = _best_run(board_obj, opp,    max_d=6)

    if opp_run == 1:   score -= 25000
    elif opp_run == 2: score -= 10000
    elif opp_run == 3: score -= 4000
    elif opp_run == 4: score -= 1200

    if my_run == 1:    score += 18000
    elif my_run == 2:  score += 7000
    elif my_run == 3:  score += 2500
    elif my_run == 4:  score += 700

    my_runners  = _count_runners(board_obj, player, max_d=3)
    opp_runners = _count_runners(board_obj, opp,    max_d=3)
    if my_runners  >= 2: score += 4000 * (my_runners  - 1)
    if opp_runners >= 2: score -= 6000 * (opp_runners - 1)

    return score


# =============================================================
# AI ENGINE  (toutes les corrections C1-C3, R3, P1)
# =============================================================
class AIEngine:
    def __init__(self, difficulty=MEDIUM):
        self.difficulty    = difficulty
        self.tt            = TranspositionTable()
        self.evaluator     = Evaluator()
        self.timeout       = 4.7
        self.start_time    = 0
        self.nodes_visited = 0
        self.killer_moves  = [[None] * 2 for _ in range(MAX_PLY)]
        self.history_table = {}
        self.timed_out     = False  # C2

    def _eval(self, board_obj, player, phase):
        if self.difficulty == STRONG:
            return eval_strong_v2(board_obj, player, phase)
        if self.difficulty == EXPERT:
            return eval_expert_v2(board_obj, player, phase)
        return self.evaluator.evaluate(board_obj, player, phase)

    def _ensure_killer_size(self, ply):
        # R3 : redimensionnement dynamique
        while len(self.killer_moves) <= ply:
            self.killer_moves.append([None, None])

    def _check_timeout(self):
        # C1 + C2 : un seul endroit pour vérifier le timeout
        if self.difficulty in (HARD, STRONG, EXPERT):
            if time.time() - self.start_time > self.timeout:
                self.timed_out = True
                return True
        return False

    def get_best_move(self, board_obj, player):
        self.nodes_visited = 0
        self.start_time    = time.time()
        self.history_table = {}
        self.timed_out     = False
        best_move          = None

        depth_limit = {EASY: 2, MEDIUM: 4, HARD: 14,
                       STRONG: 14, EXPERT: 14}.get(self.difficulty, 4)
        self.timeout = {EASY: 1.0, MEDIUM: 2.0, HARD: 4.7,
                        STRONG: 4.7, EXPERT: 4.7}.get(self.difficulty, 4.7)

        legal_moves = board_obj.get_legal_moves(player)
        if not legal_moves: return None
        if len(legal_moves) == 1: return legal_moves[0]

        # Phase de partie (utilisée par les évaluateurs)
        pawn_count = sum(1 for x in board_obj.board if x != EMPTY)
        phase = "END" if pawn_count < 10 else ("MID" if pawn_count < 24 else "OPENING")

        alpha = -math.inf
        beta  =  math.inf
        last_score = 0

        for depth in range(1, depth_limit + 1):
            if self.difficulty in (HARD, STRONG, EXPERT) and \
               time.time() - self.start_time > self.timeout:
                break

            # Aspiration window pour profondeurs > 3
            if depth > 3:
                score, move = self.minimax(board_obj, depth, alpha, beta,
                                           player, True, phase, 0)
                if not self.timed_out and (score <= alpha or score >= beta):
                    score, move = self.minimax(board_obj, depth, -math.inf, math.inf,
                                               player, True, phase, 0)
            else:
                score, move = self.minimax(board_obj, depth, -math.inf, math.inf,
                                           player, True, phase, 0)

            # C2 : on ne valide l'itération que si elle s'est terminée
            if self.timed_out:
                break

            if move is not None:
                best_move = move
                last_score = score
                alpha = score - 50
                beta  = score + 50

            elapsed = time.time() - self.start_time
            print(f"Profondeur {depth} | Score: {score} | "
                  f"Noeuds: {self.nodes_visited} | Temps: {elapsed:.2f}s")

            if self.difficulty == EASY   and depth >= 2:  break
            if self.difficulty == MEDIUM and depth >= 4:  break
            if abs(score) > 500_000: break

        return best_move

    def minimax(self, board_obj, depth, alpha, beta, player,
                is_maximizing, phase, ply):
        self.nodes_visited += 1

        # C1 : timeout vérifié périodiquement à TOUS les nœuds
        if self.nodes_visited % 2048 == 0 and self._check_timeout():
            return self._eval(board_obj, player, phase), None

        alpha_orig = alpha   # C3
        beta_orig  = beta    # C3

        # Lookup TT (utilise le hash incrémental du Board — P1)
        board_hash = board_obj.hash
        tt_entry = self.tt.lookup(board_hash)
        tt_move = None
        if tt_entry is not None:
            tt_move = tt_entry['best_move']
            if tt_entry['depth'] >= depth:
                f, s = tt_entry['flag'], tt_entry['score']
                if   f == TT_EXACT: return s, tt_move
                elif f == TT_UPPER and s <= alpha: return s, tt_move
                elif f == TT_LOWER and s >= beta:  return s, tt_move

        # Détection de fin
        win_w, _ = board_obj.is_win(WHITE)
        if win_w:
            s = WIN_SCORE - ply
            return (s if player == WHITE else -s), None
        win_b, _ = board_obj.is_win(BLACK)
        if win_b:
            s = WIN_SCORE - ply
            return (s if player == BLACK else -s), None

        if depth == 0:
            return self.quiescence(board_obj, alpha, beta, player,
                                   is_maximizing, phase, ply), None

        self._ensure_killer_size(ply)
        curr_player = player if is_maximizing else (BLACK if player == WHITE else WHITE)
        legal = board_obj.get_legal_moves(curr_player)

        # Pas de coups → joueur courant perd
        if not legal:
            s = WIN_SCORE - ply
            # curr_player perd, donc perspective player :
            return (-s if curr_player == player else s), None

        moves = self.order_moves(board_obj, legal, curr_player, ply, tt_move)
        best_move = None

        if is_maximizing:
            max_eval = -math.inf
            for move in moves:
                captured = board_obj.apply_move(move)
                ev, _    = self.minimax(board_obj, depth-1, alpha, beta,
                                        player, False, phase, ply+1)
                board_obj.undo_move(move, captured)
                if self.timed_out:
                    return max_eval if best_move else ev, best_move
                if ev > max_eval:
                    max_eval = ev; best_move = move
                if ev > alpha:
                    alpha = ev
                if beta <= alpha:
                    if captured == EMPTY:
                        self.history_table[(curr_player, move)] = \
                            self.history_table.get((curr_player, move), 0) + depth*depth
                        if self.killer_moves[ply][0] != move:
                            self.killer_moves[ply][1] = self.killer_moves[ply][0]
                            self.killer_moves[ply][0] = move
                    break

            # C3 : flag basé sur les bornes ORIGINALES
            if max_eval <= alpha_orig:
                flag = TT_UPPER
            elif max_eval >= beta_orig:
                flag = TT_LOWER
            else:
                flag = TT_EXACT
            self.tt.store(board_hash, depth, max_eval, flag, best_move)
            return max_eval, best_move
        else:
            min_eval = math.inf
            for move in moves:
                captured = board_obj.apply_move(move)
                ev, _    = self.minimax(board_obj, depth-1, alpha, beta,
                                        player, True, phase, ply+1)
                board_obj.undo_move(move, captured)
                if self.timed_out:
                    return min_eval if best_move else ev, best_move
                if ev < min_eval:
                    min_eval = ev; best_move = move
                if ev < beta:
                    beta = ev
                if beta <= alpha:
                    if captured == EMPTY:
                        self.history_table[(curr_player, move)] = \
                            self.history_table.get((curr_player, move), 0) + depth*depth
                        if self.killer_moves[ply][0] != move:
                            self.killer_moves[ply][1] = self.killer_moves[ply][0]
                            self.killer_moves[ply][0] = move
                    break

            # C3 : flag basé sur les bornes ORIGINALES
            if min_eval <= alpha_orig:
                flag = TT_UPPER
            elif min_eval >= beta_orig:
                flag = TT_LOWER
            else:
                flag = TT_EXACT
            self.tt.store(board_hash, depth, min_eval, flag, best_move)
            return min_eval, best_move

    def quiescence(self, board_obj, alpha, beta, player, is_maximizing, phase, ply):
        # C1 : timeout aussi en quiescence
        if self.nodes_visited % 2048 == 0 and self._check_timeout():
            return self._eval(board_obj, player, phase)

        stand_pat = self._eval(board_obj, player, phase)
        if is_maximizing:
            if stand_pat >= beta: return beta
            alpha = max(alpha, stand_pat)
        else:
            if stand_pat <= alpha: return alpha
            beta = min(beta, stand_pat)

        # Limite de profondeur de la quiescence pour éviter les explosions
        if ply > 32:
            return stand_pat

        curr = player if is_maximizing else (BLACK if player == WHITE else WHITE)
        captures = [m for m in board_obj.get_legal_moves(curr)
                    if board_obj.get_piece(m[1][0], m[1][1]) != EMPTY]
        if not captures: return stand_pat
        captures = self.order_moves(board_obj, captures, curr, ply, None)
        if is_maximizing:
            for m in captures:
                cap = board_obj.apply_move(m)
                s   = self.quiescence(board_obj, alpha, beta, player, False, phase, ply+1)
                board_obj.undo_move(m, cap)
                if self.timed_out: return alpha
                alpha = max(alpha, s)
                if beta <= alpha: break
            return alpha
        else:
            for m in captures:
                cap = board_obj.apply_move(m)
                s   = self.quiescence(board_obj, alpha, beta, player, True, phase, ply+1)
                board_obj.undo_move(m, cap)
                if self.timed_out: return beta
                beta = min(beta, s)
                if beta <= alpha: break
            return beta

    def order_moves(self, board_obj, moves, player, ply, tt_move):
        scored = []
        self._ensure_killer_size(ply)
        k0, k1 = self.killer_moves[ply]
        for move in moves:
            s = 0
            (r1, c1), (r2, c2) = move
            if move == tt_move:                       s += 100000
            if board_obj.get_piece(r2, c2) != EMPTY:  s += 10000
            if move == k0:                            s += 5000
            elif move == k1:                          s += 3000
            s += self.history_table.get((player, move), 0)
            s += abs(r2 - (0 if player == WHITE else 7)) * 10
            scored.append((s, move))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [m[1] for m in scored]


# =============================================================
# GAME CONTROLLER
# =============================================================
class GameController:
    def __init__(self):
        self.board      = Board()
        self.history    = []
        self.turn       = WHITE
        self.players    = {WHITE: "Humain", BLACK: "IA"}
        self.difficulty = MEDIUM
        self.ai         = AIEngine(self.difficulty)
        self.winner     = None
        self.win_reason = ""

    def reset(self, white_type, black_type, difficulty):
        self.board.reset()
        self.history    = []
        self.turn       = WHITE
        self.players    = {WHITE: white_type, BLACK: black_type}
        self.difficulty = difficulty
        self.ai         = AIEngine(difficulty)
        self.winner     = None
        self.win_reason = ""

    def play_move(self, move):
        captured = self.board.apply_move(move)
        self.history.append((move, captured))
        # Vérifier si le coup actuel a fait gagner
        win, reason = self.board.is_win(self.turn)
        if win:
            self.winner     = self.turn
            self.win_reason = reason
            return True
        # Sinon passer le trait
        self.turn = BLACK if self.turn == WHITE else WHITE
        # C4 : si l'adversaire n'a aucun coup légal, le joueur courant gagne
        if not self.board.get_legal_moves(self.turn):
            self.winner = BLACK if self.turn == WHITE else WHITE
            self.win_reason = "Aucun coup légal"
            return True
        return False

    def undo(self):
        if not self.history: return False
        count = 2 if ((self.players[WHITE] == "Humain" and self.players[BLACK] != "Humain") or
                      (self.players[BLACK] == "Humain" and self.players[WHITE] != "Humain")) else 1
        for _ in range(count):
            if not self.history: break
            move, captured = self.history.pop()
            self.turn = BLACK if self.turn == WHITE else WHITE
            self.board.undo_move(move, captured)
        self.winner = None
        self.win_reason = ""
        return True


# =============================================================
# GAME SAVER
# =============================================================
class GameSaver:
    @staticmethod
    def save(controller):
        filename = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("Fichier texte", "*.txt")],
            title="Sauvegarder la partie")
        if not filename: return
        with open(filename, 'w', encoding='utf-8') as f:
            f.write("=== PARTIE DE BREAKTHROUGH ===\n")
            f.write(f"Date : {datetime.datetime.now().strftime('%d/%m/%Y %H:%M:%S')}\n")
            f.write(f"Joueur Blanc : {controller.players[WHITE]} (Diff: {controller.difficulty})\n")
            f.write(f"Joueur Noir  : {controller.players[BLACK]} (Diff: {controller.difficulty})\n")
            res = ("Blanc gagne" if controller.winner == WHITE
                   else ("Noir gagne" if controller.winner == BLACK else "Partie en cours"))
            f.write(f"Résultat : {res} par {controller.win_reason}\n")
            f.write(f"Nombre de coups : {len(controller.history)}\n")
            f.write("=== COUPS JOUÉS ===\n\n")
            for i in range(0, len(controller.history), 2):
                m1 = controller.history[i][0]
                s1 = f"{chr(65+m1[0][1])}{m1[0][0]+1} → {chr(65+m1[1][1])}{m1[1][0]+1}"
                s2 = ""
                if i + 1 < len(controller.history):
                    m2 = controller.history[i+1][0]
                    s2 = f"    {chr(65+m2[0][1])}{m2[0][0]+1} → {chr(65+m2[1][1])}{m2[1][0]+1}"
                f.write(f"{s1}{s2}\n")
            f.write("\n=== FIN DE PARTIE ===\n")
        messagebox.showinfo("Sauvegarde", "Partie sauvegardée avec succès !")


# =============================================================
# GUI Tkinter (inchangée)  — n'est définie que si tkinter est dispo
# =============================================================
if HAS_TKINTER:
    class BreakthroughGUI:
        def __init__(self, root):
            self.root = root
            self.root.title("Breakthrough")
            self.controller = GameController()
            self.selected_square = None
            self.legal_moves_for_selected = []
            self.setup_ui()
            self.draw_board()

        def setup_ui(self):
            self.control_panel = tk.Frame(self.root, padx=10, pady=10)
            self.control_panel.pack(side=tk.RIGHT, fill=tk.Y)
            tk.Label(self.control_panel, text="Breakthrough",
                     font=("Arial", 20, "bold")).pack(pady=10)

            tk.Label(self.control_panel, text="Joueur Blanc :").pack()
            self.white_player_var = tk.StringVar(value="Humain")
            tk.OptionMenu(self.control_panel, self.white_player_var, "Humain", "IA").pack()

            tk.Label(self.control_panel, text="Joueur Noir :").pack()
            self.black_player_var = tk.StringVar(value="IA")
            tk.OptionMenu(self.control_panel, self.black_player_var, "Humain", "IA").pack()

            tk.Label(self.control_panel, text="Difficulté IA :").pack()
            self.difficulty_var = tk.StringVar(value=MEDIUM)
            tk.OptionMenu(self.control_panel, self.difficulty_var,
                          EASY, MEDIUM, HARD, STRONG, EXPERT).pack()

            tk.Button(self.control_panel, text="Nouvelle Partie",
                      command=self.new_game).pack(pady=10)
            tk.Button(self.control_panel, text="Annuler le coup",
                      command=self.undo).pack(pady=5)
            tk.Button(self.control_panel, text="Sauvegarder",
                      command=self.save_game).pack(pady=5)

            self.status_label = tk.Label(self.control_panel, text="Tour : Blancs",
                                         font=("Arial", 12))
            self.status_label.pack(pady=20)
            self.info_label = tk.Label(self.control_panel, text="",
                                       font=("Arial", 10), justify=tk.LEFT)
            self.info_label.pack()

            self.canvas_size = 600
            self.sq_size     = self.canvas_size // 9
            self.canvas = tk.Canvas(self.root, width=self.canvas_size,
                                    height=self.canvas_size, bg="white")
            self.canvas.pack(side=tk.LEFT)
            self.canvas.bind("<Button-1>", self.on_click)

        def draw_board(self):
            self.canvas.delete("all")
            for i in range(8):
                self.canvas.create_text(self.sq_size*(i+1.5), self.sq_size*8.5, text=chr(65+i))
                self.canvas.create_text(self.sq_size*0.5, self.sq_size*(7.5-i), text=str(i+1))
            for r in range(8):
                for c in range(8):
                    display_r = 7 - r
                    x1 = (c+1)*self.sq_size;  y1 = display_r*self.sq_size
                    x2 = x1+self.sq_size;     y2 = y1+self.sq_size
                    color = COLOR_LIGHT if (r+c) % 2 == 1 else COLOR_DARK
                    if self.selected_square == (r, c):
                        color = COLOR_HIGHLIGHT
                    self.canvas.create_rectangle(x1, y1, x2, y2, fill=color, outline="gray")
                    for move in self.legal_moves_for_selected:
                        if move[1] == (r, c):
                            self.canvas.create_oval(
                                x1+self.sq_size*0.3, y1+self.sq_size*0.3,
                                x2-self.sq_size*0.3, y2-self.sq_size*0.3,
                                fill="#00ff00", stipple="gray50")
                    piece = self.controller.board.get_piece(r, c)
                    if piece != EMPTY:
                        p_color = COLOR_PIECE_WHITE if piece == WHITE else COLOR_PIECE_BLACK
                        self.canvas.create_oval(x1+5, y1+5, x2-5, y2-5,
                                                fill=p_color, outline=COLOR_PIECE_OUTLINE, width=2)
            turn_str = "Blancs" if self.controller.turn == WHITE else "Noirs"
            w_count  = sum(1 for x in self.controller.board.board if x == WHITE)
            b_count  = sum(1 for x in self.controller.board.board if x == BLACK)
            self.status_label.config(text=f"Tour : {turn_str}")
            self.info_label.config(text=f"Pions Blancs : {w_count}\nPions Noirs : {b_count}")

        def on_click(self, event):
            if self.controller.winner: return
            c = (event.x // self.sq_size) - 1
            r = 7 - (event.y // self.sq_size)
            if not (0 <= r < 8 and 0 <= c < 8): return
            for move in self.legal_moves_for_selected:
                if move[1] == (r, c):
                    self.make_move(move); return
            piece = self.controller.board.get_piece(r, c)
            if piece == self.controller.turn and \
                    self.controller.players[self.controller.turn] == "Humain":
                self.selected_square = (r, c)
                all_moves = self.controller.board.get_legal_moves(self.controller.turn)
                self.legal_moves_for_selected = [m for m in all_moves if m[0] == (r, c)]
            else:
                self.selected_square = None
                self.legal_moves_for_selected = []
            self.draw_board()

        def make_move(self, move):
            finished = self.controller.play_move(move)
            self.selected_square = None
            self.legal_moves_for_selected = []
            self.draw_board()
            if finished:
                self.game_over(); return
            if self.controller.players[self.controller.turn] == "IA":
                self.root.after(100, self.ai_turn)

        def ai_turn(self):
            if self.controller.winner: return
            best_move = self.controller.ai.get_best_move(
                self.controller.board, self.controller.turn)
            if best_move:
                finished = self.controller.play_move(best_move)
                self.draw_board()
                if finished:
                    self.game_over()
                elif self.controller.players[self.controller.turn] == "IA":
                    self.root.after(100, self.ai_turn)

        def game_over(self):
            winner_name = "Blancs" if self.controller.winner == WHITE else "Noirs"
            messagebox.showinfo("Fin de partie",
                                f"Victoire des {winner_name} !\nRaison : {self.controller.win_reason}")

        def new_game(self):
            w_type = self.white_player_var.get()
            b_type = self.black_player_var.get()
            diff   = self.difficulty_var.get()
            self.controller.reset(w_type, b_type, diff)
            self.selected_square = None
            self.legal_moves_for_selected = []
            self.draw_board()
            if self.controller.players[WHITE] == "IA":
                self.ai_turn()

        def undo(self):
            self.controller.undo()
            self.selected_square = None
            self.legal_moves_for_selected = []
            self.draw_board()

        def save_game(self):
            GameSaver.save(self.controller)


    # =============================================================
# TOURNOI (R1 — random local pour l'aléa de seed)
# =============================================================
MAX_TURNS_TOURNAMENT = 200


def _jouer_partie(diff_white, diff_black, seed=None):
    # R1 : on n'altère plus le state global de random
    rng = random.Random(seed) if seed is not None else random.Random()

    board     = Board()
    ai_white  = AIEngine(diff_white)
    ai_black  = AIEngine(diff_black)
    nb_moves  = 0
    total_nd  = 0
    winner    = 0
    t0        = time.perf_counter()

    while nb_moves < MAX_TURNS_TOURNAMENT:
        turn = board.turn
        legal = board.get_legal_moves(turn)
        if not legal:
            winner = BLACK if turn == WHITE else WHITE
            break

        ai = ai_white if turn == WHITE else ai_black
        # TT propre + killers + history pour chaque coup
        ai.tt.clear()
        ai.killer_moves  = [[None]*2 for _ in range(MAX_PLY)]
        ai.history_table = {}

        move = ai.get_best_move(board, turn)
        total_nd += ai.nodes_visited

        if move is None or move not in legal:
            winner = BLACK if turn == WHITE else WHITE
            break

        board.apply_move(move)
        nb_moves += 1

        win, _ = board.is_win(turn)
        if win:
            winner = turn
            break

    return winner, nb_moves, time.perf_counter() - t0, total_nd


def tournoi(name_a, diff_a, name_b, diff_b, n=50, seed_base=0, verbose=True):
    stats = {
        "name_a": name_a, "diff_a": diff_a,
        "name_b": name_b, "diff_b": diff_b,
        "n_games": n,
        "A_wins": 0,          "B_wins": 0,         "draws": 0,
        "A_wins_as_white": 0, "A_wins_as_black": 0,
        "B_wins_as_white": 0, "B_wins_as_black": 0,
        "avg_moves": 0.0,     "avg_time_s": 0.0,
        "avg_nodes": 0.0,     "avg_ms_per_move": 0.0,
    }
    total_moves = total_time = total_nodes = 0

    for k in range(n):
        a_is_white = (k % 2 == 0)
        seed       = seed_base + k

        if a_is_white:
            w, nb, dt, nd = _jouer_partie(diff_a, diff_b, seed)
            if w == WHITE:
                stats["A_wins"] += 1; stats["A_wins_as_white"] += 1
            elif w == BLACK:
                stats["B_wins"] += 1; stats["B_wins_as_black"] += 1
            else:
                stats["draws"] += 1
        else:
            w, nb, dt, nd = _jouer_partie(diff_b, diff_a, seed)
            if w == WHITE:
                stats["B_wins"] += 1; stats["B_wins_as_white"] += 1
            elif w == BLACK:
                stats["A_wins"] += 1; stats["A_wins_as_black"] += 1
            else:
                stats["draws"] += 1

        total_moves += nb; total_time += dt; total_nodes += nd

        if verbose and (k + 1) % 10 == 0:
            print(f"  [{k+1}/{n}] A={stats['A_wins']} B={stats['B_wins']} nuls={stats['draws']}")

    stats["avg_moves"]       = round(total_moves / n, 1)
    stats["avg_time_s"]      = round(total_time  / n, 4)
    stats["avg_nodes"]       = round(total_nodes / n)
    stats["avg_ms_per_move"] = round(
        (total_time / total_moves * 1000) if total_moves else 0, 2)
    return stats


def print_stats(stats):
    a, b = stats["name_a"], stats["name_b"]
    print(f"\n{'═'*56}")
    print(f"  {a} ({stats['diff_a']})  vs  {b} ({stats['diff_b']})")
    print(f"{'─'*56}")
    print(f"  Parties          : {stats['n_games']}")
    print(f"  Victoires {a[:8]:<8}: {stats['A_wins']:>4}  "
          f"(blancs={stats['A_wins_as_white']} / noirs={stats['A_wins_as_black']})")
    print(f"  Victoires {b[:8]:<8}: {stats['B_wins']:>4}  "
          f"(blancs={stats['B_wins_as_white']} / noirs={stats['B_wins_as_black']})")
    print(f"  Nuls             : {stats['draws']:>4}")
    print(f"{'─'*56}")
    print(f"  Coups moy.       : {stats['avg_moves']}")
    print(f"  Temps moy/partie : {stats['avg_time_s']:.4f}s")
    print(f"  Nœuds moy.       : {stats['avg_nodes']:,}")
    print(f"  Temps moy/coup   : {stats['avg_ms_per_move']:.2f}ms")
    print(f"{'═'*56}")


def tournoi_complet(n=50, verbose=True):
    niveaux = [
        ("Facile",    EASY),
        ("Moyen",     MEDIUM),
        ("Difficile", HARD),
        ("Fort",      STRONG),
        ("Expert",    EXPERT),
    ]
    all_stats   = []
    nb_duels    = len(niveaux) * (len(niveaux)-1) // 2
    duel_num    = 0

    print(f"\n{'═'*56}")
    print(f"  TOURNOI BREAKTHROUGH — {n} parties par duel")
    print(f"{'═'*56}")

    for i in range(len(niveaux)):
        for j in range(i+1, len(niveaux)):
            na, da = niveaux[i]
            nb_, db = niveaux[j]
            duel_num += 1
            print(f"\n[{duel_num}/{nb_duels}] {na} vs {nb_}…", flush=True)
            s = tournoi(na, da, nb_, db, n=n,
                        seed_base=duel_num*1000, verbose=verbose)
            print_stats(s)
            all_stats.append(s)

    print(f"\n{'═'*56}")
    print("  CLASSEMENT FINAL")
    print(f"{'─'*56}")
    pts = {}
    for s in all_stats:
        pts[s["name_a"]] = pts.get(s["name_a"], 0) + s["A_wins"]
        pts[s["name_b"]] = pts.get(s["name_b"], 0) + s["B_wins"]
    for rank, (name, wins) in enumerate(
            sorted(pts.items(), key=lambda x: x[1], reverse=True), 1):
        print(f"  {rank}. {name:<12} {wins} victoires")
    print(f"{'═'*56}")

    return all_stats


def export_csv(filename, all_stats):
    fields = [
        "IA_A", "Diff_A", "IA_B", "Diff_B", "N_parties",
        "A_wins", "B_wins", "Nuls",
        "A_wins_blancs", "A_wins_noirs",
        "B_wins_blancs", "B_wins_noirs",
        "Coups_moy", "Temps_moy_s", "Noeuds_moy", "Temps_par_coup_ms",
    ]
    with open(filename, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for s in all_stats:
            w.writerow({
                "IA_A": s["name_a"],   "Diff_A": s["diff_a"],
                "IA_B": s["name_b"],   "Diff_B": s["diff_b"],
                "N_parties": s["n_games"],
                "A_wins": s["A_wins"], "B_wins": s["B_wins"],
                "Nuls":   s["draws"],
                "A_wins_blancs": s["A_wins_as_white"],
                "A_wins_noirs":  s["A_wins_as_black"],
                "B_wins_blancs": s["B_wins_as_white"],
                "B_wins_noirs":  s["B_wins_as_black"],
                "Coups_moy":     s["avg_moves"],
                "Temps_moy_s":   s["avg_time_s"],
                "Noeuds_moy":    s["avg_nodes"],
                "Temps_par_coup_ms": s["avg_ms_per_move"],
            })
    print(f"\nExporté → {filename}")


def estimate_branching_factor(n_steps=100):
    rng = random.Random(42)
    board = Board(); total = 0; count = 0
    for _ in range(n_steps):
        moves = board.get_legal_moves(board.turn)
        if not moves: break
        total += len(moves); count += 1
        board.apply_move(rng.choice(moves))
    bf = total / count if count else 0
    print(f"Facteur de branchement moyen : {bf:.2f}  (sur {count} états)")
    return bf


# =============================================================
# CLI HUMAIN vs IA
# =============================================================
def _print_board_ascii(board_obj, turn):
    print()
    print("     A   B   C   D   E   F   G   H")
    print("   ┌───┬───┬───┬───┬───┬───┬───┬───┐")
    for r in range(7, -1, -1):
        row = f" {r+1} │"
        for c in range(8):
            piece = board_obj.get_piece(r, c)
            if piece == WHITE:   row += " ○ │"
            elif piece == BLACK: row += " ● │"
            else:                row += "   │"
        row += f" {r+1}"
        print(row)
        if r > 0:
            print("   ├───┼───┼───┼───┼───┼───┼───┼───┤")
    print("   └───┴───┴───┴───┴───┴───┴───┴───┘")
    print("     A   B   C   D   E   F   G   H")
    turn_str = "Blancs ○" if turn == WHITE else "Noirs ●"
    print(f"\n  Tour : {turn_str}\n")


def _parse_move(text):
    text = text.strip().lower().replace("-", " ").replace(",", " ")
    if " " not in text and len(text) == 4:
        text = text[:2] + " " + text[2:]
    parts = text.split()
    if len(parts) != 2: return None
    try:
        c1 = ord(parts[0][0]) - ord('a'); r1 = int(parts[0][1]) - 1
        c2 = ord(parts[1][0]) - ord('a'); r2 = int(parts[1][1]) - 1
        if not (0 <= c1 < 8 and 0 <= r1 < 8 and 0 <= c2 < 8 and 0 <= r2 < 8):
            return None
        return ((r1, c1), (r2, c2))
    except (ValueError, IndexError):
        return None


def _move_to_str(move):
    (r1, c1), (r2, c2) = move
    return f"{chr(ord('a')+c1)}{r1+1}-{chr(ord('a')+c2)}{r2+1}"


def jouer_cli():
    niveaux = [("Facile", EASY), ("Moyen", MEDIUM), ("Difficile", HARD),
               ("Fort", STRONG), ("Expert", EXPERT)]

    print("\n=== HUMAIN vs IA — mode CLI ===")
    for i, (n, _) in enumerate(niveaux):
        print(f"  {i+1}. {n}")
    try:
        idx = int(input("Niveau de l'IA : ").strip()) - 1
        _, diff = niveaux[idx]
    except (ValueError, IndexError):
        print("Choix invalide, niveau Moyen par défaut.")
        diff = MEDIUM

    couleur = input("Vous jouez (b)lancs ou (n)oirs ? [b] : ").strip().lower()
    human_player = BLACK if couleur.startswith("n") else WHITE

    board = Board()
    ai = AIEngine(diff)
    history = []

    print("\nFormat des coups : 'e2 e3' ou 'e2-e3' ou 'e2e3'")
    print("Commandes : 'q' = quitter, 'u' = annuler, 'l' = lister les coups légaux\n")

    while True:
        turn = board.turn
        _print_board_ascii(board, turn)

        # Détection victoire (côté qui vient de jouer)
        prev = BLACK if turn == WHITE else WHITE
        win, reason = board.is_win(prev)
        if win:
            gagnant = "Blancs" if prev == WHITE else "Noirs"
            print(f"\n*** Victoire des {gagnant} par {reason} ! ***\n")
            return

        legal = board.get_legal_moves(turn)
        if not legal:
            gagnant = "Blancs" if turn == BLACK else "Noirs"
            print(f"\n*** {gagnant} gagnent (l'adversaire n'a plus de coups) ! ***\n")
            return

        if turn == human_player:
            entry = input("Votre coup > ").strip().lower()
            if entry in ("q", "quit", "exit"):
                print("Partie abandonnée."); return
            if entry in ("u", "undo"):
                if len(history) >= 2:
                    for _ in range(2):
                        m, cap = history.pop()
                        board.undo_move(m, cap)
                    print("(2 derniers coups annulés)")
                else:
                    print("Rien à annuler.")
                continue
            if entry in ("l", "list"):
                print("Coups légaux :", ", ".join(_move_to_str(m) for m in legal))
                continue
            move = _parse_move(entry)
            if move is None:
                print("Format invalide. Exemple : e2 e3"); continue
            if move not in legal:
                print("Coup illégal. Tape 'l' pour lister les coups possibles."); continue
            cap = board.apply_move(move)
            history.append((move, cap))
        else:
            print(f"L'IA ({diff}) réfléchit...")
            t0 = time.time()
            move = ai.get_best_move(board, turn)
            dt = time.time() - t0
            if move is None:
                print("L'IA n'a pas de coup — vous gagnez !"); return
            cap = board.apply_move(move)
            history.append((move, cap))
            print(f"  → IA joue {_move_to_str(move)}  ({dt:.2f}s)")


# =============================================================
# MENU CLI
# =============================================================
def _ask_n(msg, default):
    try: return max(1, int(input(msg).strip()))
    except ValueError: return default


def menu_cli():
    niveaux = [("Facile", EASY), ("Moyen", MEDIUM), ("Difficile", HARD),
               ("Fort", STRONG), ("Expert", EXPERT)]
    while True:
        print(f"\n{'═'*44}")
        print("  BREAKTHROUGH — Menu CLI")
        print(f"{'═'*44}")
        print("  1. Tournoi complet (toutes les IA)")
        print("  2. Duel personnalisé")
        print("  3. Estimer le facteur de branchement")
        print("  4. Jouer Humain vs IA")
        print("  5. Quitter")
        c = input("Choix : ").strip()

        if c == "1":
            n = _ask_n("Parties par duel (défaut 50) : ", 50)
            all_stats = tournoi_complet(n=n, verbose=True)
            if input("Exporter CSV ? (o/n) : ").strip().lower() == "o":
                export_csv("tournoi_resultats.csv", all_stats)

        elif c == "2":
            print("Niveaux :", ", ".join(f"{i+1}.{n}" for i,(n,_) in enumerate(niveaux)))
            try:
                ia = int(input("IA A : ").strip()) - 1
                ib = int(input("IA B : ").strip()) - 1
                n  = _ask_n("Parties (défaut 50) : ", 50)
                na, da = niveaux[ia]; nb_, db = niveaux[ib]
                s = tournoi(na, da, nb_, db, n=n, verbose=True)
                print_stats(s)
                if input("Exporter CSV ? (o/n) : ").strip().lower() == "o":
                    export_csv("duel_resultats.csv", [s])
            except (ValueError, IndexError):
                print("Choix invalide.")

        elif c == "3":
            estimate_branching_factor()

        elif c == "4":
            jouer_cli()

        elif c == "5":
            print("Au revoir."); break
        else:
            print("Choix invalide.")
# =============================================================
# AGENTS DE COMPARAISON (pour analyse expérimentale §8)
# Tous partagent la même fonction d'évaluation (Evaluator de base)
# pour isoler l'impact de l'algorithme de recherche.
# Ces agents NE remplacent PAS AIEngine — ils servent uniquement
# à mesurer empiriquement le gain apporté par chaque optimisation.
# =============================================================

class GreedyAgent:
    """Agent glouton : choisit le coup maximisant l'évaluation à profondeur 1."""
    def __init__(self):
        self.evaluator = Evaluator()
        self.nodes_visited = 0

    def get_best_move(self, board_obj, player):
        self.nodes_visited = 0
        legal = board_obj.get_legal_moves(player)
        if not legal: return None
        best_move, best_score = None, -math.inf
        for move in legal:
            self.nodes_visited += 1
            captured = board_obj.apply_move(move)
            score = self.evaluator.evaluate(board_obj, player, "OPENING")
            board_obj.undo_move(move, captured)
            if score > best_score:
                best_score, best_move = score, move
        return best_move


class MinimaxAgent:
    """Minimax pur sans élagage, profondeur fixe."""
    def __init__(self, depth=3):
        self.depth = depth
        self.evaluator = Evaluator()
        self.nodes_visited = 0

    def get_best_move(self, board_obj, player):
        self.nodes_visited = 0
        legal = board_obj.get_legal_moves(player)
        if not legal: return None
        best_score, best_move = -math.inf, None
        for move in legal:
            captured = board_obj.apply_move(move)
            score = self._mm(board_obj, self.depth - 1, player, False)
            board_obj.undo_move(move, captured)
            if score > best_score:
                best_score, best_move = score, move
        return best_move

    def _mm(self, board, depth, player, is_max):
        self.nodes_visited += 1
        opp = BLACK if player == WHITE else WHITE
        win, _ = board.is_win(player)
        if win: return WIN_SCORE
        win, _ = board.is_win(opp)
        if win: return -WIN_SCORE
        if depth == 0:
            return self.evaluator.evaluate(board, player, "OPENING")
        curr = player if is_max else opp
        legal = board.get_legal_moves(curr)
        if not legal:
            return -WIN_SCORE if is_max else WIN_SCORE
        if is_max:
            best = -math.inf
            for m in legal:
                cap = board.apply_move(m)
                s = self._mm(board, depth - 1, player, False)
                board.undo_move(m, cap)
                if s > best: best = s
            return best
        else:
            best = math.inf
            for m in legal:
                cap = board.apply_move(m)
                s = self._mm(board, depth - 1, player, True)
                board.undo_move(m, cap)
                if s < best: best = s
            return best


class AlphaBetaAgent:
    """Minimax + élagage alpha-beta (sans TT, sans iterative deepening)."""
    def __init__(self, depth=3):
        self.depth = depth
        self.evaluator = Evaluator()
        self.nodes_visited = 0

    def get_best_move(self, board_obj, player):
        self.nodes_visited = 0
        legal = board_obj.get_legal_moves(player)
        if not legal: return None
        best_score, best_move = -math.inf, None
        alpha, beta = -math.inf, math.inf
        for move in legal:
            captured = board_obj.apply_move(move)
            score = self._ab(board_obj, self.depth - 1, alpha, beta, player, False)
            board_obj.undo_move(move, captured)
            if score > best_score:
                best_score, best_move = score, move
            alpha = max(alpha, score)
        return best_move

    def _ab(self, board, depth, alpha, beta, player, is_max):
        self.nodes_visited += 1
        opp = BLACK if player == WHITE else WHITE
        win, _ = board.is_win(player)
        if win: return WIN_SCORE
        win, _ = board.is_win(opp)
        if win: return -WIN_SCORE
        if depth == 0:
            return self.evaluator.evaluate(board, player, "OPENING")
        curr = player if is_max else opp
        legal = board.get_legal_moves(curr)
        if not legal:
            return -WIN_SCORE if is_max else WIN_SCORE
        if is_max:
            v = -math.inf
            for m in legal:
                cap = board.apply_move(m)
                s = self._ab(board, depth - 1, alpha, beta, player, False)
                board.undo_move(m, cap)
                if s > v: v = s
                alpha = max(alpha, v)
                if beta <= alpha: break
            return v
        else:
            v = math.inf
            for m in legal:
                cap = board.apply_move(m)
                s = self._ab(board, depth - 1, alpha, beta, player, True)
                board.undo_move(m, cap)
                if s < v: v = s
                beta = min(beta, v)
                if beta <= alpha: break
            return v


class AlphaBetaTTAgent:
    """Minimax + alpha-beta + table de transposition Zobrist."""
    def __init__(self, depth=3):
        self.depth = depth
        self.evaluator = Evaluator()
        self.tt = TranspositionTable()
        self.nodes_visited = 0

    def get_best_move(self, board_obj, player):
        self.nodes_visited = 0
        self.tt.clear()
        legal = board_obj.get_legal_moves(player)
        if not legal: return None
        best_score, best_move = -math.inf, None
        alpha, beta = -math.inf, math.inf
        for move in legal:
            captured = board_obj.apply_move(move)
            score = self._abtt(board_obj, self.depth - 1, alpha, beta, player, False)
            board_obj.undo_move(move, captured)
            if score > best_score:
                best_score, best_move = score, move
            alpha = max(alpha, score)
        return best_move

    def _abtt(self, board, depth, alpha, beta, player, is_max):
        self.nodes_visited += 1
        alpha_orig, beta_orig = alpha, beta
        h = board.hash
        entry = self.tt.lookup(h)
        if entry and entry['depth'] >= depth:
            f, s = entry['flag'], entry['score']
            if f == TT_EXACT: return s
            elif f == TT_UPPER and s <= alpha: return s
            elif f == TT_LOWER and s >= beta: return s
        opp = BLACK if player == WHITE else WHITE
        win, _ = board.is_win(player)
        if win: return WIN_SCORE
        win, _ = board.is_win(opp)
        if win: return -WIN_SCORE
        if depth == 0:
            return self.evaluator.evaluate(board, player, "OPENING")
        curr = player if is_max else opp
        legal = board.get_legal_moves(curr)
        if not legal:
            return -WIN_SCORE if is_max else WIN_SCORE
        if is_max:
            v = -math.inf
            for m in legal:
                cap = board.apply_move(m)
                s = self._abtt(board, depth - 1, alpha, beta, player, False)
                board.undo_move(m, cap)
                if s > v: v = s
                alpha = max(alpha, v)
                if beta <= alpha: break
            flag = TT_UPPER if v <= alpha_orig else (TT_LOWER if v >= beta_orig else TT_EXACT)
        else:
            v = math.inf
            for m in legal:
                cap = board.apply_move(m)
                s = self._abtt(board, depth - 1, alpha, beta, player, True)
                board.undo_move(m, cap)
                if s < v: v = s
                beta = min(beta, v)
                if beta <= alpha: break
            flag = TT_UPPER if v <= alpha_orig else (TT_LOWER if v >= beta_orig else TT_EXACT)
        self.tt.store(h, depth, v, flag, None)
        return v

# =============================================================
# POINT D'ENTRÉE
# =============================================================
if __name__ == "__main__":
    import sys
    if "--cli" in sys.argv:
        menu_cli()
    elif "--play" in sys.argv:
        jouer_cli()
    elif "--test" in sys.argv:
        # exécute les tests unitaires
        import subprocess
        subprocess.run([sys.executable, "test_breakthrough.py"])
    else:
        root = tk.Tk()
        gui  = BreakthroughGUI(root)
        root.mainloop()