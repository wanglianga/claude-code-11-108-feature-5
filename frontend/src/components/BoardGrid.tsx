import { Fragment } from "react";
import { BOARD_COLUMNS } from "../boardUtil";
import type { BoardMove } from "../types";

interface Props {
  size: number;
  moves: BoardMove[];
  // 仅渲染前 at 步（回放）；undefined 表示全部
  at?: number;
  // 裁判视角：未公开步用半透明描边区分，绝不与公开步混淆
  markNonPublic?: boolean;
  visibleCount?: number;
}

/** 本地 9×9 棋盘：按步序实际回放棋子；坐标列 A-H/J、行 1-9（行号自下而上）。 */
export default function BoardGrid({ size, moves, at, markNonPublic, visibleCount }: Props) {
  const shown = at === undefined ? moves : moves.slice(0, Math.max(0, at));
  const stoneAt = new Map<string, BoardMove>();
  shown.forEach((m) => stoneAt.set(m.coord, m));
  const rows = Array.from({ length: size }, (_, i) => size - i); // 9 → 1

  return (
    <div className="board-wrap">
      <div className="board-grid" style={{ gridTemplateColumns: `auto repeat(${size}, 1fr)` }}>
        <div className="board-corner" />
        {BOARD_COLUMNS.slice(0, size).map((c) => (
          <div key={`col-${c}`} className="board-axis">{c}</div>
        ))}
        {rows.map((row) => (
          <Fragment key={`rowline-${row}`}>
            <div className="board-axis">{row}</div>
            {BOARD_COLUMNS.slice(0, size).map((col) => {
              const key = `${col}${row}`;
              const m = stoneAt.get(key);
              const nonPublic =
                markNonPublic && visibleCount !== undefined && m !== undefined &&
                m.step_no > visibleCount;
              return (
                <div key={key} className="board-cell">
                  {m && (
                    <span
                      className={`stone stone-${m.color}${nonPublic ? " stone-private" : ""}${
                        m.revised ? " stone-revised" : ""
                      }`}
                      title={`第${m.step_no}步 ${m.color === "black" ? "黑" : "白"} ${m.coord}${
                        nonPublic ? "（未公开）" : ""
                      }${m.revised ? "（已修订）" : ""}`}
                    >
                      {m.step_no}
                    </span>
                  )}
                </div>
              );
            })}
          </Fragment>
        ))}
      </div>
    </div>
  );
}
