"""延迟观赛纯逻辑单元测试：双政策算例、连续/交替/空落点、缺口不可跨越。"""
from datetime import datetime, timedelta, timezone

import pytest

from app import observe


def t(second: int) -> datetime:
    base = datetime(2026, 11, 28, 0, 0, 0, tzinfo=timezone.utc)
    return base + timedelta(seconds=second)


def rec(step: int, coord: str, color: str | None = None) -> dict:
    return {
        "step_no": step,
        "color": color or observe.expected_color(step),
        "coord": coord,
        "conflicts": [],
    }


# ---------- 坐标 ----------

def test_coord_skips_i_and_bounds():
    assert observe.parse_coord("A1") == (0, 1)
    assert observe.parse_coord("J9") == (8, 9)
    assert observe.parse_coord("H5") == (7, 5)
    assert not observe.valid_coord("I1")      # 跳过 I 列
    assert not observe.valid_coord("A0")
    assert not observe.valid_coord("A10")
    assert not observe.valid_coord("Z3")
    assert observe.normalize_coord("a1") == "A1"


def test_expected_color_alternates():
    assert observe.expected_color(1) == "black"
    assert observe.expected_color(2) == "white"
    assert observe.expected_color(3) == "black"


# ---------- 连续谱 ----------

def test_continuous_sequence_all_confirmed():
    records = [rec(1, "A1"), rec(2, "B2"), rec(3, "C3")]
    verdict = observe.evaluate_sequence(records)
    assert all(v[0] for v in verdict.values())


def test_missing_step_blocks_later():
    # 只有第 1、3 步，缺第 2 步：不能靠最大步号跨越缺口
    records = [rec(1, "A1"), rec(3, "C3")]
    verdict = observe.evaluate_sequence(records)
    assert verdict[1] == (True, None)
    assert verdict[3][0] is False


def test_backfill_restores_continuity():
    # 补录第 2 步后整条恢复
    records = [rec(1, "A1"), rec(2, "B2"), rec(3, "C3")]
    verdict = observe.evaluate_sequence(records)
    assert all(v[0] for v in verdict.values())


def test_conflict_step_pending():
    r = rec(2, "B2")
    r["conflicts"] = ["同一步存在冲突坐标"]
    verdict = observe.evaluate_sequence([rec(1, "A1"), r, rec(3, "C3")])
    assert verdict[1][0] is True
    assert verdict[2][0] is False
    assert verdict[3][0] is False  # 冲突步之后也不算连续谱


def test_wrong_color_pending():
    records = [rec(1, "A1"), rec(2, "B2", color="black"), rec(3, "C3")]
    verdict = observe.evaluate_sequence(records)
    assert verdict[1][0] is True
    assert verdict[2][0] is False
    assert verdict[3][0] is False


def test_occupied_point_pending():
    records = [rec(1, "A1"), rec(2, "A1")]
    verdict = observe.evaluate_sequence(records)
    assert verdict[1][0] is True
    assert verdict[2][0] is False


def test_out_of_board_pending():
    records = [rec(1, "A1"), rec(2, "Z9")]
    verdict = observe.evaluate_sequence(records)
    assert verdict[2][0] is False


# ---------- 可见前缀：题目算例 ----------

def _three_moves():
    # 第 1、2、3 步分别在 0、10、40 秒确认
    return [
        {"confirmed_at": t(0)},
        {"confirmed_at": t(10)},
        {"confirmed_at": t(40)},
    ]


def test_time_policy_worked_example():
    moves = _three_moves()
    # 45 秒、延迟 30 秒：仅第 1（30 秒到点）、第 2（40 秒到点）可见 → 2 步
    p45 = observe.visible_prefix(moves, delay_seconds=30, hold_last=0,
                                 now=t(45), full_released=False)
    assert p45.count == 2
    # 下一条释放时刻 = 第 3 步 40 + 30 = 70 秒
    assert p45.next_release_at == t(70)
    # 70 秒仍无新步：第 3 步到点 → 3 步（停走后旧步仍陆续显示）
    p70 = observe.visible_prefix(moves, delay_seconds=30, hold_last=0,
                                 now=t(70), full_released=False)
    assert p70.count == 3
    assert p70.next_release_at is None


def test_steps_policy_worked_example():
    moves = _three_moves()
    # 扣住最新 2 步：45 秒只见第 1 步
    p45 = observe.visible_prefix(moves, delay_seconds=0, hold_last=2,
                                 now=t(45), full_released=False)
    assert p45.count == 1
    # 70 秒仍无新步：保持落子差距，仍只见 1 步（慢局久不更新）
    p70 = observe.visible_prefix(moves, delay_seconds=0, hold_last=2,
                                 now=t(70), full_released=False)
    assert p70.count == 1


def test_time_policy_keeps_releasing_when_paused():
    # 停走后没有新步，旧步仍按固定时长陆续释放
    moves = _three_moves()
    assert observe.visible_prefix(moves, delay_seconds=30, hold_last=0,
                                  now=t(35), full_released=False).count == 1
    assert observe.visible_prefix(moves, delay_seconds=30, hold_last=0,
                                  now=t(69), full_released=False).count == 2


def test_steps_policy_holds_gap_as_game_grows():
    moves = [{"confirmed_at": t(i * 100)} for i in range(1, 6)]  # 慢局 5 步
    p = observe.visible_prefix(moves, delay_seconds=0, hold_last=2,
                               now=t(1000), full_released=False)
    assert p.count == 3  # 始终保持 2 步差距


def test_full_release_overrides_policy():
    moves = _three_moves()
    p = observe.visible_prefix(moves, delay_seconds=30, hold_last=0,
                               now=t(5), full_released=True)
    assert p.count == 3


def test_empty_board_prefix():
    p = observe.visible_prefix([], delay_seconds=30, hold_last=0,
                               now=t(10), full_released=False)
    assert p.count == 0 and p.next_release_at is None


def test_policy_kind():
    assert observe.policy_kind(30, 0) == "time"
    assert observe.policy_kind(0, 2) == "steps"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
