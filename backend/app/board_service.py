"""棋盘录子与延迟观赛的业务层。

职责边界：
- 裁判接口（staff）：全谱、待核步、修订历史、政策配置、全谱批准；
- 公开接口（public）：只按当前可见前缀输出，最新执方/未公开坐标/未公开修订一律不送出；
- observe 模块承担纯计算，本模块承担 ORM 适配、权限与留痕。
"""
from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from . import observe
from .models import Board, Game, Move, MoveRevision, Player, utcnow
from .services import log_event


# ---------- 读取与适配 ----------

def get_board(db: Session, game_id: int) -> Board | None:
    return db.query(Board).filter(Board.game_id == game_id).first()


def get_board_or_404(db: Session, game_id: int) -> Board:
    board = get_board(db, game_id)
    if board is None:
        raise HTTPException(404, "该对局尚未开赛或无棋盘")
    return board


def _ordered_moves(board: Board) -> list[Move]:
    return sorted(board.moves, key=lambda m: m.step_no)


def _reevaluate(db: Session, board: Board) -> None:
    """按连续、交替、空落点、冲突重算每条步是否属于已确认连续谱。

    缺口之后的步一律不算连续谱，不靠最大步号跨越；补步后重算可恢复。
    """
    records = []
    for m in _ordered_moves(board):
        records.append({
            "step_no": m.step_no,
            "color": m.color,
            "coord": m.coord,
            "conflicts": [m.note] if m.note and "冲突" in m.note else [],
        })
    verdict = observe.evaluate_sequence(records)
    for m in _ordered_moves(board):
        ok, reason = verdict[m.step_no]
        m.confirmed = ok
        if ok:
            m.note = None  # 补步/修订后恢复连续谱，清除旧待核备注
        elif not m.note:
            m.note = reason


def _continuous_confirmed_moves(board: Board) -> list[Move]:
    """当前已确认连续谱（缺口处截断，缺口后的待核步不在其中），按步号升序。"""
    out: list[Move] = []
    for m in _ordered_moves(board):
        if not m.confirmed:
            break
        out.append(m)
    return out


def _prefix_count(board: Board, now: datetime) -> int:
    confirmed = [
        {"confirmed_at": m.confirmed_at} for m in _continuous_confirmed_moves(board)
    ]
    return observe.visible_prefix(
        confirmed,
        delay_seconds=board.delay_seconds,
        hold_last=board.hold_last,
        now=now,
        full_released=board.full_released,
    ).count


def _next_release_at(board: Board, now: datetime) -> datetime | None:
    confirmed = [
        {"confirmed_at": m.confirmed_at} for m in _continuous_confirmed_moves(board)
    ]
    return observe.visible_prefix(
        confirmed,
        delay_seconds=board.delay_seconds,
        hold_last=board.hold_last,
        now=now,
        full_released=board.full_released,
    ).next_release_at


# ---------- 序列化 ----------

def _player_brief(db: Session, pid: int | None) -> dict | None:
    if pid is None:
        return None
    p = db.get(Player, pid)
    return None if p is None else {"id": p.id, "code": p.code, "name": p.name, "club": p.club}


def _game_header(db: Session, board: Board) -> dict:
    g = db.get(Game, board.game_id)
    return {
        "game_id": board.game_id,
        "board_id": board.id,
        "size": board.size,
        "table_no": g.table_no if g else None,
        "round_number": g.round.number if g else None,
        "player1": _player_brief(db, g.player1_id) if g else None,
        "player2": _player_brief(db, g.player2_id) if g else None,
        "game_status": g.status if g else None,
    }


def _policy_block(board: Board) -> dict:
    return {
        "policy": observe.policy_kind(board.delay_seconds, board.hold_last),
        "delay_seconds": board.delay_seconds,
        "hold_last": board.hold_last,
    }


def _revision_public(r: MoveRevision) -> dict:
    return {
        "step_no": r.step_no,
        "old_coord": r.old_coord,
        "new_coord": r.new_coord,
        "reason": r.reason,
        "revised_at": r.created_at.isoformat(),
    }


def staff_board_out(db: Session, board: Board) -> dict:
    """裁判全谱视角：含待核步、备注、全部修订与政策状态。"""
    now = utcnow()
    prefix = _prefix_count(board, now)
    moves = [
        {
            "step_no": m.step_no,
            "color": m.color,
            "coord": m.coord,
            "confirmed_at": m.confirmed_at.isoformat(),
            "confirmed": m.confirmed,
            "note": m.note,
            "revised": m.revision_count > 0,
            "revision_count": m.revision_count,
            "public": m.step_no <= prefix,
        }
        for m in _ordered_moves(board)
    ]
    revisions = [
        {
            "step_no": r.step_no,
            "old_coord": r.old_coord,
            "new_coord": r.new_coord,
            "reason": r.reason,
            "was_public": r.was_public,
            "revised_at": r.created_at.isoformat(),
        }
        for r in db.query(MoveRevision)
        .filter(MoveRevision.board_id == board.id)
        .order_by(MoveRevision.id)
        .all()
    ]
    return {
        **_game_header(db, board),
        **_policy_block(board),
        "board_status": board.status,
        "pause_reason": board.pause_reason,
        "paused_at": board.paused_at.isoformat() if board.paused_at else None,
        "full_released": board.full_released,
        "released_at": board.released_at.isoformat() if board.released_at else None,
        "total_steps": len(_ordered_moves(board)),
        "confirmed_continuous": len(_continuous_confirmed_moves(board)),
        "visible_count": prefix,
        "server_time": now.isoformat(),
        "moves": moves,
        "revisions": revisions,
    }


def public_board_out(db: Session, board: Board, at: int | None = None) -> dict:
    """观众视角：仅获准棋盘的可见前缀、步序与暂停原因；不送最新执方与未公开坐标。"""
    now = utcnow()
    visible = _prefix_count(board, now)
    if at is not None and at > visible:
        raise HTTPException(
            409, f"越界跳转：当前可见前缀仅 {visible} 步，不能请求第 {at} 步之后的内容"
        )
    capped = visible if at is None else max(0, at)
    prefix_moves = _continuous_confirmed_moves(board)[:capped]
    public_revisions = [
        _revision_public(r)
        for r in db.query(MoveRevision)
        .filter(MoveRevision.board_id == board.id, MoveRevision.was_public.is_(True))
        .order_by(MoveRevision.id)
        .all()
        if r.step_no <= visible
    ]
    return {
        **_game_header(db, board),
        **_policy_block(board),
        "board_status": board.status,
        "pause_reason": board.pause_reason if board.status == "paused" else None,
        "full_released": board.full_released,
        "visible_count": visible,
        "max_replay": visible,
        "replay_at": capped,
        "has_more": len(_continuous_confirmed_moves(board)) > visible,
        "next_release_at": (
            _next_release_at(board, now).isoformat()
            if _next_release_at(board, now) else None
        ),
        "server_time": now.isoformat(),
        "moves": [
            {
                "step_no": m.step_no,
                "color": m.color,
                "coord": m.coord,
                "confirmed_at": m.confirmed_at.isoformat(),
                "revised": m.revision_count > 0,
                "revision_count": m.revision_count,
            }
            for m in prefix_moves
        ],
        "revisions": public_revisions,
    }


# ---------- 写操作 ----------

def ensure_board(db: Session, game: Game) -> Board:
    board = get_board(db, game.id)
    if board is None:
        board = Board(game_id=game.id, size=observe.BOARD_SIZE,
                      delay_seconds=30, hold_last=0, status="active")
        db.add(board)
        db.flush()
        log_event(db, "system", "board_created",
                  {"game": game.id, "table": game.table_no, "policy": "time:30s"})
    return board


def add_move(
    db: Session, board: Board, *, step_no: int, color: str, coord: str,
    actor: str, confirmed_at: datetime | None = None,
) -> tuple[Move, str | None]:
    """录子；返回 (落子记录, 提示)。重复回执幂等，冲突/交替/占用步标记待核。"""
    if board.status == "paused":
        raise HTTPException(409, "棋盘已暂停，请先恢复后再录子")
    if board.status == "ended":
        raise HTTPException(409, "棋盘已结束，不能再录子；如需变更请走修订")
    key = observe.normalize_coord(coord)
    if not observe.valid_coord(key, board.size):
        raise HTTPException(422, f"坐标 {coord!r} 越界：9×9 棋盘列为 A-H/J、行 1-9")
    if color != observe.expected_color(step_no):
        raise HTTPException(422, f"第 {step_no} 步应为{observe.expected_color(step_no)}方，执子方不交替")

    existing = next((m for m in board.moves if m.step_no == step_no), None)
    if existing is not None:
        if existing.coord == key and existing.color == color:
            return existing, "重复回执：该步已记录，未重复落子"
        existing.confirmed = False
        existing.note = f"冲突坐标：新报 {key} 与原录 {existing.coord} 不一致，待裁判核实"
        _reevaluate(db, board)
        log_event(db, actor, "move_conflict",
                  {"game": board.game_id, "step": step_no, "new": key, "old": existing.coord})
        db.commit()
        raise HTTPException(409, f"第 {step_no} 步存在冲突坐标，已标记待核，后续步暂停计入连续谱")

    occupied = {m.coord for m in _ordered_moves(board)}
    stamp = confirmed_at or utcnow()
    move = Move(board_id=board.id, step_no=step_no, color=color, coord=key,
                confirmed_at=stamp, confirmed=True)
    if key in occupied:
        move.confirmed = False
        move.note = "落点已被先前落子占用，待裁判核实"
    # 通过关系集合追加，保证同事务内重算连续谱时能立即看到新步
    board.moves.append(move)
    db.flush()
    _reevaluate(db, board)
    if not move.confirmed and not move.note:
        move.note = "存在缺步，待补齐核实"
    log_event(db, actor, "move_recorded", {
        "game": board.game_id, "step": step_no, "color": color, "coord": key,
        "backfill": confirmed_at is not None, "confirmed": move.confirmed,
    })
    db.commit()
    note = None if move.confirmed else f"第 {step_no} 步已录但待核：{move.note}"
    return move, note


def set_policy(db: Session, board: Board, *, delay_seconds: int, hold_last: int,
               actor: str) -> None:
    if delay_seconds > 0 and hold_last > 0:
        raise HTTPException(422, "时间政策与步数政策只能二选一")
    if delay_seconds == 0 and hold_last == 0:
        raise HTTPException(422, "必须选择一种政策：固定延迟秒数 > 0，或扣住最新步数 > 0")
    board.delay_seconds = delay_seconds
    board.hold_last = hold_last
    log_event(db, actor, "board_policy_changed", {
        "game": board.game_id,
        "policy": observe.policy_kind(delay_seconds, hold_last),
        "delay_seconds": delay_seconds, "hold_last": hold_last,
    })
    db.commit()


def pause(db: Session, board: Board, reason: str, actor: str) -> None:
    if board.status == "ended":
        raise HTTPException(409, "棋盘已结束，不能暂停")
    if board.status == "paused":
        raise HTTPException(409, "棋盘已处于暂停状态")
    board.status = "paused"
    board.pause_reason = reason
    board.paused_at = utcnow()
    log_event(db, actor, "board_paused", {"game": board.game_id, "reason": reason})
    db.commit()


def resume(db: Session, board: Board, actor: str) -> None:
    if board.status != "paused":
        raise HTTPException(409, "棋盘未暂停，无需恢复")
    board.status = "active"
    log_event(db, actor, "board_resumed", {"game": board.game_id})
    board.pause_reason = None
    board.paused_at = None
    db.commit()


def end_board(db: Session, board: Board, actor: str = "system") -> None:
    if board.status != "ended":
        board.status = "ended"
        log_event(db, actor, "board_ended", {"game": board.game_id})
        db.commit()


def revise_move(db: Session, board: Board, step_no: int, new_coord: str,
                reason: str, actor: str) -> Move:
    move = next((m for m in board.moves if m.step_no == step_no), None)
    if move is None:
        raise HTTPException(404, f"第 {step_no} 步不存在，不能修订；请先补录")
    key = observe.normalize_coord(new_coord)
    if not observe.valid_coord(key, board.size):
        raise HTTPException(422, f"坐标 {new_coord!r} 越界")
    if key == move.coord:
        raise HTTPException(422, "新坐标与原坐标相同，无需修订")
    others = {m.coord for m in board.moves if m.step_no != step_no}
    if key in others:
        raise HTTPException(409, f"坐标 {key} 已被其他步占用，不能修订到该点")
    was_public = move.step_no <= _prefix_count(board, utcnow())
    revision = MoveRevision(
        move_id=move.id, board_id=board.id, step_no=step_no,
        old_coord=move.coord, new_coord=key, reason=reason, was_public=was_public,
    )
    db.add(revision)
    old = move.coord
    move.coord = key
    move.superseded = True
    move.revision_count += 1
    move.note = None  # 修订是冲突/待核的裁决出口，清除旧冲突标记后重新核算
    db.flush()
    _reevaluate(db, board)
    log_event(db, actor, "move_revised", {
        "game": board.game_id, "step": step_no, "old": old, "new": key,
        "reason": reason, "was_public": was_public,
        "public_rebuilt": was_public,
    })
    db.commit()
    return move


def release_full(db: Session, board: Board, reason: str, actor: str) -> None:
    """赛事结束不自动公开；裁判长批准全谱才解除延迟。"""
    if board.full_released:
        raise HTTPException(409, "全谱已批准公开，无需重复操作")
    board.full_released = True
    board.released_at = utcnow()
    log_event(db, actor, "board_full_released",
              {"game": board.game_id, "reason": reason})
    db.commit()


def end_board_if_confirmed(db: Session, game: Game) -> None:
    board = get_board(db, game.id)
    if board is not None and game.status == "confirmed" and board.status != "ended":
        end_board(db, board)
