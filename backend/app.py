import chess
from flask import Flask, jsonify, request
from flask_cors import CORS
from engine import Engine

app = Flask(__name__)
CORS(app)
engine = Engine()

# level -> (max search depth, time limit in seconds)
LEVELS = {"easy": (1, 0.2), "medium": (3, 1.0), "hard": (6, 3.0)}


def snapshot(board, moves, san, info=None):
    legal = {}
    for m in board.legal_moves:
        legal.setdefault(chess.square_name(m.from_square), set()).add(chess.square_name(m.to_square))
    status, winner = "ongoing", None
    if board.is_checkmate():
        status, winner = "checkmate", "black" if board.turn == chess.WHITE else "white"
    elif board.is_stalemate():
        status = "stalemate"
    elif board.is_insufficient_material() or board.is_game_over(claim_draw=True):
        status = "draw"
    elif board.is_check():
        status = "check"
    check_sq = None
    if board.is_check():
        check_sq = chess.square_name(board.king(board.turn))
    return {
        "fen": board.fen(),
        "moves": moves,
        "san": san,
        "turn": "white" if board.turn == chess.WHITE else "black",
        "legal": {k: sorted(v) for k, v in legal.items()},
        "status": status,
        "winner": winner,
        "check_square": check_sq,
        "last": [moves[-1][:2], moves[-1][2:4]] if moves else None,
        "info": info,
    }


@app.post("/api/play")
def play():
    data = request.get_json(force=True)
    board, san = chess.Board(), []
    try:
        for u in data.get("moves", []):
            m = chess.Move.from_uci(u)
            san.append(board.san(m))
            board.push(m)
        moves = list(data.get("moves", []))
        if data.get("move"):
            m = chess.Move.from_uci(data["move"])
            if m not in board.legal_moves:
                return jsonify(error="Illegal move"), 400
            san.append(board.san(m))
            board.push(m)
            moves.append(m.uci())
    except ValueError:
        return jsonify(error="Bad move list"), 400

    info = None
    if data.get("engine") and not board.is_game_over(claim_draw=True):
        depth, secs = LEVELS.get(data.get("level", "medium"), LEVELS["medium"])
        res = engine.search(board, depth, secs)
        san.append(board.san(res["move"]))
        board.push(res["move"])
        moves.append(res["move"].uci())
        info = {k: v for k, v in res.items() if k != "move"}
    return jsonify(snapshot(board, moves, san, info))


if __name__ == "__main__":
    app.run(port=5000, debug=False)
