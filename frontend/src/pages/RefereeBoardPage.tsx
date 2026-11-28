import { useCallback, useEffect, useMemo, useState } from "react";
import { api, post, put } from "../api";
import type { AuthState, CurrentRound, Game, StaffBoard } from "../types";
import { BOARD_COLUMNS, BOARD_SIZE, BOARD_STATUS_LABEL, COLOR_LABEL, POLICY_LABEL } from "../boardUtil";
import BoardGrid from "../components/BoardGrid";

interface Props {
  auth: AuthState | null;
  onChanged: () => void;
}

export default function RefereeBoardPage({ auth, onChanged }: Props) {
  const [games, setGames] = useState<Game[]>([]);
  const [gameId, setGameId] = useState<number | null>(null);
  const [board, setBoard] = useState<StaffBoard | null>(null);
  const [msg, setMsg] = useState<{ text: string; err: boolean } | null>(null);

  // 录子表单
  const [stepNo, setStepNo] = useState(1);
  const [color, setColor] = useState<"black" | "white">("black");
  const [coord, setCoord] = useState("A1");
  // 政策表单
  const [delaySeconds, setDelaySeconds] = useState(30);
  const [holdLast, setHoldLast] = useState(2);

  const staff = auth !== null;
  const chief = auth?.role === "chief";

  const loadGames = useCallback(async () => {
    const cur = await api<CurrentRound>("/rounds/current");
    const gs = await api<Game[]>(`/games?round_id=${cur.round.id}`);
    const started = gs.filter((g) => !g.is_bye && g.status !== "draft");
    setGames(started);
    return started;
  }, []);

  const loadBoard = useCallback(async (id: number) => {
    const b = await api<StaffBoard>(`/games/${id}/board`);
    setBoard(b);
    setStepNo(b.total_steps + 1);
    setColor((b.total_steps + 1) % 2 === 1 ? "black" : "white");
    setDelaySeconds(b.delay_seconds || 30);
    setHoldLast(b.hold_last || 2);
  }, []);

  useEffect(() => {
    if (!staff) return;
    loadGames().then((gs) => {
      if (gs.length > 0) setGameId((prev) => prev ?? gs[0].id);
    }).catch(() => undefined);
  }, [staff, loadGames]);

  useEffect(() => {
    if (gameId === null) return;
    loadBoard(gameId).catch((e) => setMsg({ text: e instanceof Error ? e.message : "加载棋盘失败", err: true }));
  }, [gameId, loadBoard]);

  // 轮询：便于看到延迟释放与公开前缀变化（重连后同样自动恢复）
  useEffect(() => {
    if (gameId === null || !staff) return;
    const timer = setInterval(() => loadBoard(gameId).catch(() => undefined), 4000);
    return () => clearInterval(timer);
  }, [gameId, staff, loadBoard]);

  const run = async (fn: () => Promise<StaffBoard>, okText: string) => {
    setMsg(null);
    try {
      const b = await fn();
      setBoard(b);
      setMsg({ text: b.note || okText, err: !!b.note });
      onChanged();
    } catch (e) {
      setMsg({ text: e instanceof Error ? e.message : "操作失败", err: true });
    }
  };

  const nextStep = useMemo(() => (board ? board.total_steps + 1 : 1), [board]);

  if (!staff) {
    return <div className="panel"><h2>裁判录盘</h2><p className="hint">请先以裁判/裁判长账号登录。</p></div>;
  }

  const submitMove = () =>
    run(
      () => post<StaffBoard>(`/games/${gameId}/board/moves`, { step_no: stepNo, color, coord }),
      `第 ${stepNo} 步已录入（${COLOR_LABEL[color]} ${coord}）`,
    ).then(() => {
      setStepNo((s) => s + 1);
      setColor(stepNo % 2 === 1 ? "white" : "black");
    });

  const submitPolicy = (kind: "time" | "steps") =>
    run(
      () =>
        put<StaffBoard>(`/games/${gameId}/board/policy`,
          kind === "time" ? { delay_seconds: delaySeconds, hold_last: 0 }
                          : { delay_seconds: 0, hold_last: holdLast }),
      "延迟政策已更新",
    );

  const pause = () => {
    const reason = window.prompt("暂停原因（将对观众公开）", "选手长考/设备核对");
    if (!reason) return;
    run(() => post<StaffBoard>(`/games/${gameId}/board/pause`, { reason }), "棋盘已暂停");
  };

  const revise = () => {
    const s = window.prompt("要修订第几步？", String(nextStep - 1));
    if (s === null) return;
    const c = window.prompt("修订后的坐标（A-H/J + 1-9）", "");
    if (!c) return;
    const reason = window.prompt("修订理由（必填）", "");
    if (!reason) return;
    run(() => post<StaffBoard>(`/games/${gameId}/board/moves/${Number(s)}/revise`,
      { coord: c, reason }), `第 ${s} 步已修订，公开盘已按规则重建`);
  };

  const release = () => {
    const reason = window.prompt("批准公开全谱的理由", "赛事结束，裁判长核准全谱");
    if (!reason) return;
    run(() => post<StaffBoard>(`/games/${gameId}/board/release`, { reason }),
      "全谱已批准，延迟解除");
  };

  return (
    <div>
      <div className="panel">
        <h2>裁判录盘（本地 9×9 棋盘 · 模拟端）</h2>
        <p className="hint">
          步记录仅含步号、黑白、坐标与服务端确认时刻，系统只校验连续、交替与空落点，不据此判胜负。
          缺步或冲突落子标记待核，后续步不计入连续谱；重复回执不重复落子。
        </p>
        <div className="action-group">
          <span className="group-label">选择对局：</span>
          <select value={gameId ?? ""} onChange={(e) => setGameId(Number(e.target.value))}>
            {games.map((g) => (
              <option key={g.id} value={g.id}>
                台{g.table_no} {g.player1?.name} vs {g.player2?.name}（{g.status}）
              </option>
            ))}
          </select>
          {games.length === 0 && <span className="hint">当前轮尚无已发布/开赛对局</span>}
        </div>
        {msg && <div className={msg.err ? "message err" : "message"}>{msg.text}</div>}
      </div>

      {board && (
        <>
          <div className="panel">
            <h3>
              台{board.table_no} {board.player1?.name} vs {board.player2?.name}
              <span className="badge blue" style={{ marginLeft: 8 }}>
                {BOARD_STATUS_LABEL[board.board_status]}
              </span>
              <span className="badge" style={{ marginLeft: 8 }}>{POLICY_LABEL[board.policy]}</span>
              {board.full_released && <span className="badge green" style={{ marginLeft: 8 }}>全谱已公开</span>}
            </h3>
            {board.pause_reason && (
              <p className="hint">暂停原因：{board.pause_reason}（{board.paused_at}）</p>
            )}
            <div className="board-layout">
              <BoardGrid size={board.size} moves={board.moves} markNonPublic visibleCount={board.visible_count} />
              <div className="board-side">
                <div className="stat-row">
                  <span>总步数 {board.total_steps}</span>
                  <span>连续谱 {board.confirmed_continuous}</span>
                  <span className="badge green">观众可见 {board.visible_count}</span>
                </div>

                <h4>录子</h4>
                <div className="action-group wrap">
                  <label>步号 <input type="number" min={1} value={stepNo}
                    onChange={(e) => {
                      const n = Number(e.target.value);
                      setStepNo(n);
                      setColor(n % 2 === 1 ? "black" : "white");
                    }} style={{ width: 70 }} /></label>
                  <label>执方
                    <select value={color} onChange={(e) => setColor(e.target.value as "black" | "white")}>
                      <option value="black">黑方</option>
                      <option value="white">白方</option>
                    </select>
                  </label>
                  <label>坐标
                    <select value={coord[0]} onChange={(e) => setCoord(e.target.value + coord.slice(1))}>
                      {BOARD_COLUMNS.slice(0, BOARD_SIZE).map((c) => <option key={c}>{c}</option>)}
                    </select>
                    <select value={coord.slice(1)} onChange={(e) => setCoord(coord[0] + e.target.value)}>
                      {Array.from({ length: BOARD_SIZE }, (_, i) => i + 1).map((r) =>
                        <option key={r}>{r}</option>)}
                    </select>
                  </label>
                  <button onClick={submitMove} disabled={board.board_status !== "active"}>录入落子</button>
                </div>
                <p className="hint">执方按步号自动交替（奇黑偶白），可手动纠正；下一应录：第 {nextStep} 步。</p>

                <h4>延迟政策（二选一）</h4>
                <div className="action-group wrap">
                  <label>固定延迟秒数
                    <input type="number" min={1} value={delaySeconds}
                      onChange={(e) => setDelaySeconds(Number(e.target.value))} style={{ width: 80 }} /></label>
                  <button onClick={() => submitPolicy("time")}
                    className={board.policy === "time" ? "" : "ghost"}>启用时间政策</button>
                  <label>扣住最新步数
                    <input type="number" min={1} value={holdLast}
                      onChange={(e) => setHoldLast(Number(e.target.value))} style={{ width: 70 }} /></label>
                  <button onClick={() => submitPolicy("steps")}
                    className={board.policy === "steps" ? "" : "ghost"}>启用步数政策</button>
                </div>

                <h4>对局控制</h4>
                <div className="action-group wrap">
                  {board.board_status !== "paused" ? (
                    <button className="ghost" onClick={pause}
                      disabled={board.board_status === "ended"}>暂停并填写原因</button>
                  ) : (
                    <button onClick={() => run(() => post<StaffBoard>(`/games/${gameId}/board/resume`),
                      "棋盘已恢复")}>恢复对局</button>
                  )}
                  <button className="ghost" onClick={revise}>修订某步坐标</button>
                  {chief && !board.full_released && (
                    <button onClick={release}>裁判长批准公开全谱</button>
                  )}
                </div>
              </div>
            </div>
          </div>

          <div className="panel">
            <h4>全谱步序（含未公开与待核，仅裁判可见）</h4>
            <table>
              <thead><tr><th>步号</th><th>执方</th><th>坐标</th><th>确认时刻</th><th>状态</th><th>公开</th></tr></thead>
              <tbody>
                {board.moves.map((m) => (
                  <tr key={m.step_no} className={m.confirmed === false ? "row-pending" : ""}>
                    <td>{m.step_no}</td>
                    <td>{COLOR_LABEL[m.color]}</td>
                    <td>{m.coord}{m.revised ? `（修订×${m.revision_count}）` : ""}</td>
                    <td>{m.confirmed_at}</td>
                    <td>{m.confirmed === false ? <span className="badge red">待核：{m.note}</span>
                      : <span className="badge green">连续谱</span>}</td>
                    <td>{m.public ? "已公开" : <span className="badge">未公开</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {board.revisions.length > 0 && (
              <>
                <h4>修订历史</h4>
                <table>
                  <thead><tr><th>步号</th><th>原坐标</th><th>新坐标</th><th>理由</th><th>修订时是否已公开</th></tr></thead>
                  <tbody>
                    {board.revisions.map((r, i) => (
                      <tr key={i}>
                        <td>{r.step_no}</td><td>{r.old_coord}</td><td>{r.new_coord}</td>
                        <td>{r.reason}</td>
                        <td>{r.was_public ? "是（公开盘已重建并标修订）" : "否（仍守延迟，未补发全量）"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}
          </div>
        </>
      )}
    </div>
  );
}
