import { useEffect, useMemo, useState } from "react";

const API = "/api/play";
const FILES = "abcdefgh".split("");
const GLYPH = { k: "♚", q: "♛", r: "♜", b: "♝", n: "♞", p: "♟" };

function parseFen(fen) {
  const board = {};
  fen.split(" ")[0].split("/").forEach((row, i) => {
    let f = 0;
    for (const ch of row) {
      if (/\d/.test(ch)) f += Number(ch);
      else board[FILES[f++] + (8 - i)] = ch;
    }
  });
  return board;
}

const fmtEval = (cp) => {
  if (Math.abs(cp) > 90000) return cp > 0 ? "Mate for White" : "Mate for Black";
  return (cp > 0 ? "+" : "") + (cp / 100).toFixed(2);
};

export default function App() {
  const [data, setData] = useState(null);
  const [color, setColor] = useState("white");
  const [level, setLevel] = useState("medium");
  const [selected, setSelected] = useState(null);
  const [pending, setPending] = useState(null);
  const [thinking, setThinking] = useState(false);
  const [error, setError] = useState("");
  const [lastInfo, setLastInfo] = useState(null);

  async function call(payload) {
    setThinking(true);
    try {
      const r = await fetch(API, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const j = await r.json();
      if (!r.ok) throw new Error(j.error || "Request failed");
      setData(j);
      if (j.info) setLastInfo(j.info);
      setError("");
    } catch (e) {
      setError("Can't reach the engine. Start the Python server: cd backend && python app.py");
    } finally {
      setThinking(false);
      setPending(null);
    }
  }

  function newGame(c = color, lv = level) {
    setSelected(null);
    setLastInfo(null);
    call({ moves: [], level: lv, engine: c === "black" });
  }

  useEffect(() => { newGame(); }, []); // eslint-disable-line

  const board = useMemo(() => pending ?? (data ? parseFen(data.fen) : {}), [pending, data]);
  if (!data) return <main className="app"><p className="note">{error || "Starting…"}</p></main>;

  const over = ["checkmate", "stalemate", "draw"].includes(data.status);
  const myTurn = data.turn === color && !over && !thinking;

  function clickSquare(sq) {
    if (!myTurn) return;
    if (selected && data.legal[selected]?.includes(sq)) return move(selected, sq);
    setSelected(data.legal[sq] ? sq : null);
  }

  function move(from, to) {
    const piece = board[from];
    const promo = piece.toLowerCase() === "p" && (to[1] === "8" || to[1] === "1") ? "q" : "";
    const next = { ...board };
    delete next[from];
    next[to] = promo ? (piece === piece.toUpperCase() ? "Q" : "q") : piece;
    setPending(next);
    setSelected(null);
    call({ moves: data.moves, move: from + to + promo, level, engine: true });
  }

  function undo() {
    const n = Math.min(data.turn === color ? 2 : 1, data.moves.length);
    const moves = data.moves.slice(0, data.moves.length - n);
    setSelected(null);
    call({ moves, level, engine: moves.length === 0 && color === "black" });
  }

  const ranks = color === "white" ? [8, 7, 6, 5, 4, 3, 2, 1] : [1, 2, 3, 4, 5, 6, 7, 8];
  const files = color === "white" ? FILES : [...FILES].reverse();

  let status = "Your move";
  if (thinking) status = "Engine is thinking…";
  else if (data.status === "checkmate") status = `Checkmate: ${data.winner} wins`;
  else if (data.status === "stalemate") status = "Stalemate: draw";
  else if (data.status === "draw") status = "Draw";
  else if (data.turn !== color) status = "Engine to move";
  else if (data.status === "check") status = "Your move: you are in check";

  const pairs = [];
  for (let i = 0; i < data.san.length; i += 2) pairs.push([data.san[i], data.san[i + 1]]);

  return (
    <main className="app">
      <section className="boardWrap">
        <div className="board" role="grid" aria-label="Chess board">
          {ranks.map((rank) =>
            files.map((file) => {
              const sq = file + rank;
              const dark = (FILES.indexOf(file) + rank) % 2 === 1;
              const piece = board[sq];
              const cls = ["sq", dark ? "dark" : "light"];
              if (selected === sq) cls.push("sel");
              if (data.last?.includes(sq)) cls.push("last");
              if (data.check_square === sq) cls.push("check");
              if (selected && data.legal[selected]?.includes(sq)) cls.push(piece ? "capture" : "target");
              return (
                <button key={sq} className={cls.join(" ")} onClick={() => clickSquare(sq)}
                        aria-label={sq + (piece ? " " + piece : "")}>
                  {piece && (
                    <span className={"piece " + (piece === piece.toUpperCase() ? "w" : "b")}>
                      {GLYPH[piece.toLowerCase()] + "\uFE0E"}
                    </span>
                  )}
                  {file === files[0] && <i className="rk">{rank}</i>}
                  {rank === ranks[7] && <i className="fl">{file}</i>}
                </button>
              );
            })
          )}
        </div>
      </section>

      <aside className="panel">
        <h1>Chess Engine</h1>
        <p className="status" data-over={over}>{status}</p>
        {error && <p className="error">{error}</p>}

        <div className="row">
          <label>Difficulty
            <select value={level} onChange={(e) => setLevel(e.target.value)}>
              <option value="easy">Easy (depth 1)</option>
              <option value="medium">Medium (depth 3)</option>
              <option value="hard">Hard (depth 6, 3 s)</option>
            </select>
          </label>
          <label>You play
            <select value={color} onChange={(e) => { setColor(e.target.value); newGame(e.target.value); }}>
              <option value="white">White</option>
              <option value="black">Black</option>
            </select>
          </label>
        </div>
        <div className="row">
          <button className="btn primary" onClick={() => newGame()}>New game</button>
          <button className="btn" onClick={undo} disabled={thinking || data.moves.length < 1}>Undo</button>
        </div>

        {lastInfo && (
          <dl className="stats">
            <div><dt>Depth reached</dt><dd>{lastInfo.depth}</dd></div>
            <div><dt>Nodes searched</dt><dd>{lastInfo.nodes.toLocaleString()}</dd></div>
            <div><dt>Search time</dt><dd>{lastInfo.seconds}s</dd></div>
            <div><dt>Evaluation</dt><dd>{fmtEval(lastInfo.score)}</dd></div>
          </dl>
        )}

        <ol className="moves">
          {pairs.map((p, i) => (
            <li key={i}><span>{i + 1}.</span><b>{p[0]}</b><b>{p[1] || ""}</b></li>
          ))}
        </ol>
      </aside>
    </main>
  );
}
