"""
Chess engine: negamax + alpha-beta, iterative deepening, transposition table,
quiescence search, MVV-LVA / killer-move ordering, piece-square-table evaluation.
Move generation and rules come from the `python-chess` library; the AI is ours.
"""
import time
import chess
import chess.polyglot

INF = 10**9
MATE = 100_000
EXACT, LOWER, UPPER = 0, 1, 2

VALUES = {chess.PAWN: 100, chess.KNIGHT: 320, chess.BISHOP: 330,
          chess.ROOK: 500, chess.QUEEN: 900, chess.KING: 0}

# Piece-square tables, written rank 8 -> rank 1 (white's point of view).
PST = {
    chess.PAWN: [0,0,0,0,0,0,0,0, 50,50,50,50,50,50,50,50, 10,10,20,30,30,20,10,10,
                 5,5,10,25,25,10,5,5, 0,0,0,20,20,0,0,0, 5,-5,-10,0,0,-10,-5,5,
                 5,10,10,-20,-20,10,10,5, 0,0,0,0,0,0,0,0],
    chess.KNIGHT: [-50,-40,-30,-30,-30,-30,-40,-50, -40,-20,0,0,0,0,-20,-40,
                   -30,0,10,15,15,10,0,-30, -30,5,15,20,20,15,5,-30,
                   -30,0,15,20,20,15,0,-30, -30,5,10,15,15,10,5,-30,
                   -40,-20,0,5,5,0,-20,-40, -50,-40,-30,-30,-30,-30,-40,-50],
    chess.BISHOP: [-20,-10,-10,-10,-10,-10,-10,-20, -10,0,0,0,0,0,0,-10,
                   -10,0,5,10,10,5,0,-10, -10,5,5,10,10,5,5,-10,
                   -10,0,10,10,10,10,0,-10, -10,10,10,10,10,10,10,-10,
                   -10,5,0,0,0,0,5,-10, -20,-10,-10,-10,-10,-10,-10,-20],
    chess.ROOK: [0,0,0,0,0,0,0,0, 5,10,10,10,10,10,10,5, -5,0,0,0,0,0,0,-5,
                 -5,0,0,0,0,0,0,-5, -5,0,0,0,0,0,0,-5, -5,0,0,0,0,0,0,-5,
                 -5,0,0,0,0,0,0,-5, 0,0,0,5,5,0,0,0],
    chess.QUEEN: [-20,-10,-10,-5,-5,-10,-10,-20, -10,0,0,0,0,0,0,-10,
                  -10,0,5,5,5,5,0,-10, -5,0,5,5,5,5,0,-5,
                  0,0,5,5,5,5,0,-5, -10,5,5,5,5,5,0,-10,
                  -10,0,5,0,0,0,0,-10, -20,-10,-10,-5,-5,-10,-10,-20],
    chess.KING: [-30,-40,-40,-50,-50,-40,-40,-30, -30,-40,-40,-50,-50,-40,-40,-30,
                 -30,-40,-40,-50,-50,-40,-40,-30, -30,-40,-40,-50,-50,-40,-40,-30,
                 -20,-30,-30,-40,-40,-30,-30,-20, -10,-20,-20,-20,-20,-20,-20,-10,
                 20,20,0,0,0,0,20,20, 20,30,10,0,0,10,30,20],
}
KING_END = [-50,-40,-30,-20,-20,-30,-40,-50, -30,-20,-10,0,0,-10,-20,-30,
            -30,-10,20,30,30,20,-10,-30, -30,-10,30,40,40,30,-10,-30,
            -30,-10,30,40,40,30,-10,-30, -30,-10,20,30,30,20,-10,-30,
            -30,-30,0,0,0,0,-30,-30, -50,-30,-30,-30,-30,-30,-30,-50]


class SearchTimeout(Exception):
    pass


class Engine:
    def __init__(self):
        self.tt = {}
        self.nodes = 0
        self.deadline = 0.0
        self.killers = [[None, None] for _ in range(128)]

    # ---------- evaluation (centipawns, side-to-move perspective) ----------
    def evaluate(self, board):
        endgame = not (board.queens)
        score = 0
        for sq, p in board.piece_map().items():
            t = p.piece_type
            table = KING_END if (t == chess.KING and endgame) else PST[t]
            if p.color == chess.WHITE:
                score += VALUES[t] + table[sq ^ 56]
            else:
                score -= VALUES[t] + table[sq]
        return score if board.turn == chess.WHITE else -score

    # ---------- move ordering ----------
    def order(self, board, moves, tt_move, ply):
        def key(m):
            if m == tt_move:
                return 10_000_000
            s = 0
            if board.is_capture(m):
                victim = board.piece_type_at(m.to_square) or chess.PAWN
                s += 10_000 + 10 * VALUES[victim] - VALUES[board.piece_type_at(m.from_square)]
            elif m in self.killers[ply]:
                s += 5_000
            if m.promotion:
                s += VALUES[m.promotion]
            return s
        return sorted(moves, key=key, reverse=True)

    # ---------- search ----------
    def quiesce(self, board, alpha, beta):
        self.nodes += 1
        stand = self.evaluate(board)
        if stand >= beta:
            return beta
        alpha = max(alpha, stand)
        caps = sorted(board.generate_legal_captures(),
                      key=lambda m: 10 * VALUES[board.piece_type_at(m.to_square) or chess.PAWN]
                      - VALUES[board.piece_type_at(m.from_square)], reverse=True)
        for m in caps:
            board.push(m)
            try:
                score = -self.quiesce(board, -beta, -alpha)
            finally:
                board.pop()
            if score >= beta:
                return beta
            alpha = max(alpha, score)
        return alpha

    def negamax(self, board, depth, alpha, beta, ply):
        self.nodes += 1
        if self.nodes & 2047 == 0 and time.time() > self.deadline:
            raise SearchTimeout
        if ply > 0 and (board.is_repetition(2) or board.halfmove_clock >= 100
                        or board.is_insufficient_material()):
            return 0

        key = chess.polyglot.zobrist_hash(board)
        alpha0 = alpha
        tt_move = None
        entry = self.tt.get(key)
        if entry:
            e_depth, e_score, e_flag, tt_move = entry
            if e_depth >= depth and ply > 0 and abs(e_score) < MATE - 1000:
                if e_flag == EXACT:
                    return e_score
                if e_flag == LOWER:
                    alpha = max(alpha, e_score)
                else:
                    beta = min(beta, e_score)
                if alpha >= beta:
                    return e_score

        if board.is_check() and ply < 40:
            depth += 1  # check extension
        if depth <= 0:
            return self.quiesce(board, alpha, beta)

        moves = list(board.legal_moves)
        if not moves:
            return -MATE + ply if board.is_check() else 0

        best, best_move = -INF, None
        for m in self.order(board, moves, tt_move, ply):
            board.push(m)
            try:
                score = -self.negamax(board, depth - 1, -beta, -alpha, ply + 1)
            finally:
                board.pop()
            if score > best:
                best, best_move = score, m
            alpha = max(alpha, best)
            if alpha >= beta:
                if not board.is_capture(m) and m != self.killers[ply][0]:
                    self.killers[ply][1] = self.killers[ply][0]
                    self.killers[ply][0] = m
                break

        flag = UPPER if best <= alpha0 else LOWER if best >= beta else EXACT
        self.tt[key] = (depth, best, flag, best_move)
        return best

    def search(self, board, max_depth=4, time_limit=1.0):
        """Return dict(move, score_cp_white, depth, nodes, seconds)."""
        start = time.time()
        self.deadline = start + time_limit
        self.nodes = 0
        self.killers = [[None, None] for _ in range(128)]
        if len(self.tt) > 400_000:
            self.tt.clear()

        root = list(board.legal_moves)
        best_move, best_score, reached = root[0], 0, 0
        for depth in range(1, max_depth + 1):
            try:
                alpha, cur_best, cur_score = -INF, None, -INF
                for m in self.order(board, root, best_move, 0):
                    board.push(m)
                    try:
                        s = -self.negamax(board, depth - 1, -INF, -alpha, 1)
                    finally:
                        board.pop()
                    if s > cur_score:
                        cur_score, cur_best = s, m
                    alpha = max(alpha, cur_score)
            except SearchTimeout:
                break
            best_move, best_score, reached = cur_best, cur_score, depth
            if abs(best_score) > MATE - 100:
                break

        white_score = best_score if board.turn == chess.WHITE else -best_score
        return {"move": best_move, "score": white_score, "depth": reached,
                "nodes": self.nodes, "seconds": round(time.time() - start, 2)}
