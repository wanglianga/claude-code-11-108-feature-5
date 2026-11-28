"""棋盘录子（裁判）与延迟观赛（公开）路由。

权限边界：
- /api/games/{id}/board/* 写操作与全谱读取需要裁判/裁判长；
- /api/public/boards/* 免登录，只返回当前可见前缀，绝不夹带未公开坐标、最新执方；
- 全谱批准仅裁判长；裁判 token 不能用于扩大观众可见范围。
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import board_service
from ..db import get_db
from ..models import Game, Round, User
from ..schemas import MoveIn, PauseIn, PolicyIn, ReleaseIn, ReviseIn
from ..security import require_chief, require_staff
from ..services import current_round, get_tournament

staff_router = APIRouter(prefix="/api/games/{game_id}/board", tags=["board-referee"])
public_router = APIRouter(prefix="/api/public/boards", tags=["board-public"])


# ---------------- 裁判端 ----------------

@staff_router.get("")
def staff_view(
    game_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff),
):
    board = board_service.get_board_or_404(db, game_id)
    return board_service.staff_board_out(db, board)


@staff_router.post("/moves", status_code=201)
def record_move(
    game_id: int,
    body: MoveIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff),
):
    board = board_service.get_board_or_404(db, game_id)
    _, note = board_service.add_move(
        db, board, step_no=body.step_no, color=body.color,
        coord=body.coord, actor=user.display_name,
    )
    out = board_service.staff_board_out(db, board)
    if note:
        out["note"] = note
    return out


@staff_router.put("/policy")
def update_policy(
    game_id: int,
    body: PolicyIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff),
):
    board = board_service.get_board_or_404(db, game_id)
    board_service.set_policy(
        db, board, delay_seconds=body.delay_seconds,
        hold_last=body.hold_last, actor=user.display_name,
    )
    return board_service.staff_board_out(db, board)


@staff_router.post("/pause")
def pause_board(
    game_id: int,
    body: PauseIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff),
):
    board = board_service.get_board_or_404(db, game_id)
    board_service.pause(db, board, body.reason, user.display_name)
    return board_service.staff_board_out(db, board)


@staff_router.post("/resume")
def resume_board(
    game_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff),
):
    board = board_service.get_board_or_404(db, game_id)
    board_service.resume(db, board, user.display_name)
    return board_service.staff_board_out(db, board)


@staff_router.post("/moves/{step_no}/revise")
def revise_move(
    game_id: int,
    step_no: int,
    body: ReviseIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff),
):
    board = board_service.get_board_or_404(db, game_id)
    board_service.revise_move(db, board, step_no, body.coord, body.reason,
                              user.display_name)
    return board_service.staff_board_out(db, board)


@staff_router.post("/release")
def release_full(
    game_id: int,
    body: ReleaseIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_chief),
):
    """赛事结束也不自动公开；裁判长批准后全谱才解除延迟。"""
    board = board_service.get_board_or_404(db, game_id)
    board_service.release_full(db, board, body.reason, user.display_name)
    return board_service.staff_board_out(db, board)


# ---------------- 公开端（免登录、按前缀裁剪） ----------------

@public_router.get("")
def list_public_boards(db: Session = Depends(get_db)):
    """当前轮已开赛（有棋盘）的台号清单；只给元信息，不含任何未公开步。"""
    tournament = get_tournament(db)
    rnd = current_round(db, tournament.id)
    if rnd is None:
        return {"boards": []}
    games = (
        db.query(Game)
        .filter(Game.round_id == rnd.id, Game.is_bye.is_(False))
        .order_by(Game.table_no)
        .all()
    )
    out = []
    for g in games:
        board = board_service.get_board(db, g.id)
        if board is None:
            continue
        header = board_service.public_board_out(db, board)
        out.append({
            "game_id": g.id,
            "table_no": g.table_no,
            "round_number": rnd.number,
            "player1": header["player1"],
            "player2": header["player2"],
            "board_status": header["board_status"],
            "policy": header["policy"],
            "visible_count": header["visible_count"],
            "full_released": header["full_released"],
            "pause_reason": header["pause_reason"],
        })
    return {"round_number": rnd.number, "boards": out}


@public_router.get("/{game_id}")
def public_view(game_id: int, at: int | None = None, db: Session = Depends(get_db)):
    board = board_service.get_board_or_404(db, game_id)
    if at is not None and at < 0:
        raise HTTPException(422, "回放位置不能为负")
    return board_service.public_board_out(db, board, at=at)
