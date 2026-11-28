"""延迟观赛纯逻辑：坐标校验、连续谱核算、可见前缀计算。

本模块不依赖 ORM/数据库，入参均为普通 dict/dataclass，便于单元测试；
路由层负责把 ORM 对象适配成这里的记录结构。

核心约束（对应需求）：
- 9×9 棋盘，列 A-H、J（跳过 I），行 1-9；
- 步记录只有步号、黑白、坐标、服务端确认时刻，不据此判胜负；
- 检查连续、交替、空落点；缺步或冲突落子待核，后续不算已确认连续谱，
  不得靠最大步号跨越缺口；
- 可见前缀两种政策：确认后固定时长（时间）/ 一直扣住最新若干步（步数）；
- 全谱批准后才解除延迟，赛事结束本身不解除。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

BOARD_SIZE = 9
# 围棋记谱惯例跳过字母 I
COLUMNS = "ABCDEFGHJ"
BLACK = "black"
WHITE = "white"


def normalize_coord(coord: str) -> str:
    return (coord or "").strip().upper()


def parse_coord(coord: str, size: int = BOARD_SIZE) -> tuple[int, int]:
    """返回 (列下标 0..size-1, 行号 1..size)；非法坐标抛 ValueError。"""
    key = normalize_coord(coord)
    if len(key) != 2 or key[0] not in COLUMNS[:size] or not key[1].isdigit():
        raise ValueError(f"坐标 {coord!r} 越界或格式错误")
    col = COLUMNS.index(key[0])
    row = int(key[1])
    if not 1 <= row <= size:
        raise ValueError(f"坐标 {coord!r} 行号越界")
    return col, row


def valid_coord(coord: str, size: int = BOARD_SIZE) -> bool:
    try:
        parse_coord(coord, size)
        return True
    except ValueError:
        return False


def expected_color(step_no: int) -> str:
    """奇数步黑方、偶数步白方（交替）。"""
    return BLACK if step_no % 2 == 1 else WHITE


def evaluate_sequence(records: list[dict]) -> dict[int, tuple[bool, str | None]]:
    """重算每条记录是否属于「已确认连续谱」。

    records 元素：{step_no, color, coord, conflicts: list[str]}
    返回 {step_no: (confirmed, reason)}；reason 非空表示待核原因。

    从第 1 步起逐条衔接：任一步缺步、冲突、颜色不交替、坐标越界或落点已占用，
    该步及其后全部不进入连续谱——最大步号不能跨越缺口。
    """
    by_step = {r["step_no"]: r for r in records}
    result: dict[int, tuple[bool, str | None]] = {}
    occupied: set[str] = set()
    step = 1
    while step in by_step:
        rec = by_step[step]
        if rec.get("conflicts"):
            result[step] = (False, "同一步存在冲突坐标，待裁判核实")
            break
        if rec["color"] != expected_color(step):
            result[step] = (False, "执子方与步号不交替，待裁判核实")
            break
        key = normalize_coord(rec["coord"])
        if not valid_coord(key):
            result[step] = (False, "坐标越界，待裁判核实")
            break
        if key in occupied:
            result[step] = (False, "落点已被先前落子占用，待裁判核实")
            break
        occupied.add(key)
        result[step] = (True, None)
        step += 1
    # 缺口之后的记录（含缺口本身若之后补录）一律不算连续谱
    for s in by_step:
        if s not in result:
            result[s] = (False, "前置存在缺步或待核步，不进入已确认连续谱")
    return result


@dataclass
class Prefix:
    """当前可见前缀。count=可见步数；next_release_at 仅时间政策可能非空。"""

    count: int
    next_release_at: datetime | None


def visible_prefix(
    confirmed: list[dict],
    *,
    delay_seconds: int,
    hold_last: int,
    now: datetime,
    full_released: bool,
) -> Prefix:
    """按主办方选定政策计算可见前缀。confirmed 须为连续谱内、按步号升序的记录，
    每条含服务端 confirmed_at（datetime）。

    - 全谱已批准：全部可见；
    - 时间政策（delay_seconds>0）：confirmed_at + 固定时长 <= now 才可见，
      停走期间旧步仍会陆续到点释放；
    - 步数政策（delay_seconds==0, hold_last>0）：始终扣住最新 hold_last 步，
      慢局无新步时差距不变、长时间不更新。
    """
    if full_released:
        return Prefix(len(confirmed), None)
    if delay_seconds > 0:
        count = 0
        next_release_at: datetime | None = None
        for m in confirmed:
            release_at = m["confirmed_at"] + timedelta(seconds=delay_seconds)
            if release_at <= now:
                count += 1
            else:
                next_release_at = release_at
                break
        return Prefix(count, next_release_at)
    return Prefix(max(0, len(confirmed) - hold_last), None)


def policy_kind(delay_seconds: int, hold_last: int) -> str:
    return "time" if delay_seconds > 0 else "steps"
