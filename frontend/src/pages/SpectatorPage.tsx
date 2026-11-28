import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { PublicBoard, PublicBoardList } from "../types";
import { BOARD_STATUS_LABEL, COLOR_LABEL, POLICY_LABEL } from "../boardUtil";
import BoardGrid from "../components/BoardGrid";

/** 公开观赛：免登录，只能看到服务端按政策计算的可见前缀；拖条与刷新都受前缀限制。 */
export default function SpectatorPage() {
  const [list, setList] = useState<PublicBoardList | null>(null);
  const [gameId, setGameId] = useState<number | null>(null);
  const [board, setBoard] = useState<PublicBoard | null>(null);
  const [replayAt, setReplayAt] = useState<number | null>(null); // null = 跟随最新前缀
  const [offline, setOffline] = useState(false);
  const [error, setError] = useState("");
  const replayRef = useRef<number | null>(null);
  replayRef.current = replayAt;

  const fetchBoard = useCallback(async (id: number, at: number | null) => {
    const qs = at === null ? "" : `?at=${at}`;
    const b = await api<PublicBoard>(`/public/boards/${id}${qs}`);
    setBoard(b);
    setOffline(false);
    setError("");
    return b;
  }, []);

  // 台号清单
  useEffect(() => {
    api<PublicBoardList>("/public/boards")
      .then((l) => {
        setList(l);
        setGameId((prev) => prev ?? (l.boards[0]?.game_id ?? null));
      })
      .catch(() => setOffline(true));
    const timer = setInterval(() => {
      api<PublicBoardList>("/public/boards").then(setList).catch(() => undefined);
    }, 5000);
    return () => clearInterval(timer);
  }, []);

  // 轮询当前棋盘；断线后继续轮询自动重连，断线不等于赛事结束
  useEffect(() => {
    if (gameId === null) return;
    let alive = true;
    const tick = () =>
      fetchBoard(gameId, replayRef.current)
        .then((b) => {
          // 可见前缀增长后，若停在旧回放位则保持；越界（服务端 409）时回最新
          if (alive && replayRef.current !== null && replayRef.current > b.visible_count) {
            setReplayAt(null);
          }
        })
        .catch((e) => {
          if (!alive) return;
          setOffline(true);
          if (e instanceof Error && e.message.includes("越界")) {
            setReplayAt(null);
            fetchBoard(gameId, null).catch(() => undefined);
          }
        });
    tick();
    const timer = setInterval(tick, 3000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [gameId, fetchBoard]);

  const onSlider = (n: number) => {
    if (gameId === null) return;
    setReplayAt(n === (board?.visible_count ?? 0) ? null : n);
    fetchBoard(gameId, n === (board?.visible_count ?? 0) ? null : n).catch((e) =>
      setError(e instanceof Error ? e.message : "回放失败"));
  };

  const goLive = () => {
    setReplayAt(null);
    if (gameId !== null) fetchBoard(gameId, null).catch(() => undefined);
  };

  return (
    <div>
      <div className="panel">
        <h2>公开观赛 · 延迟回放</h2>
        <p className="hint">
          观众只能跟棋，不能偷看最新落子：服务端按主办方政策（固定时长 / 扣住最新若干步）计算可见前缀，
          未公开坐标、最新执方不会送到本页。断线会自动重连，断线不代表赛事结束。
        </p>
        {offline && <div className="message err">与服务端连接中断，正在自动重连…（已显示的棋谱保留）</div>}
        {error && <div className="message err">{error}</div>}
        <div className="action-group">
          <span className="group-label">选择棋盘：</span>
          <select value={gameId ?? ""} onChange={(e) => { setGameId(Number(e.target.value)); setReplayAt(null); }}>
            {list?.boards.map((b) => (
              <option key={b.game_id} value={b.game_id}>
                台{b.table_no} {b.player1?.name} vs {b.player2?.name}（可见 {b.visible_count} 步）
              </option>
            ))}
          </select>
          {list && list.boards.length === 0 && <span className="hint">当前轮暂无已开赛棋盘</span>}
        </div>
      </div>

      {board && (
        <div className="panel">
          <h3>
            台{board.table_no} {board.player1?.name} vs {board.player2?.name}
            <span className="badge blue" style={{ marginLeft: 8 }}>{BOARD_STATUS_LABEL[board.board_status]}</span>
            <span className="badge" style={{ marginLeft: 8 }}>{POLICY_LABEL[board.policy]}</span>
            {board.full_released && <span className="badge green" style={{ marginLeft: 8 }}>全谱已公开</span>}
          </h3>
          {board.pause_reason && (
            <div className="message">赛事暂停：{board.pause_reason}</div>
          )}
          <div className="stat-row">
            <span className="badge green">当前可见 {board.visible_count} 步</span>
            {board.has_more && <span className="badge red">尚有最新落子按延迟政策扣住</span>}
            {board.policy === "time" && board.next_release_at && !board.full_released && (
              <span className="hint">下一手预计释放：{board.next_release_at}</span>
            )}
            {board.policy === "steps" && !board.full_released && (
              <span className="hint">步数政策：始终扣住最新 {board.hold_last} 步，慢局可能久不更新</span>
            )}
          </div>

          <div className="board-layout">
            <BoardGrid size={board.size} moves={board.moves} />
            <div className="board-side">
              <h4>回放拖条（服务端按可见前缀限制）</h4>
              <input
                type="range" min={0} max={board.visible_count}
                value={board.replay_at}
                onChange={(e) => onSlider(Number(e.target.value))}
                disabled={board.visible_count === 0}
              />
              <div className="action-group">
                <span className="hint">回放至第 {board.replay_at} / {board.visible_count} 步</span>
                {replayAt !== null && <button className="small ghost" onClick={goLive}>回到最新</button>}
              </div>

              <h4>已公开步序</h4>
              <table>
                <thead><tr><th>步号</th><th>执方</th><th>坐标</th><th>确认时刻</th></tr></thead>
                <tbody>
                  {board.moves.map((m) => (
                    <tr key={m.step_no} className={m.step_no > board.replay_at ? "row-dim" : ""}>
                      <td>{m.step_no}</td>
                      <td>{COLOR_LABEL[m.color]}</td>
                      <td>{m.coord}{m.revised ? `（已修订×${m.revision_count}）` : ""}</td>
                      <td>{m.confirmed_at}</td>
                    </tr>
                  ))}
                  {board.moves.length === 0 && <tr><td colSpan={4} className="hint">暂无可公开落子</td></tr>}
                </tbody>
              </table>

              {board.revisions.length > 0 && (
                <>
                  <h4>公开修订记录（公开盘已重建）</h4>
                  <table>
                    <thead><tr><th>步号</th><th>原坐标</th><th>新坐标</th><th>理由</th></tr></thead>
                    <tbody>
                      {board.revisions.map((r, i) => (
                        <tr key={i}><td>{r.step_no}</td><td>{r.old_coord}</td><td>{r.new_coord}</td><td>{r.reason}</td></tr>
                      ))}
                    </tbody>
                  </table>
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
