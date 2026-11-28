export const BOARD_COLUMNS = "ABCDEFGHJ".split("");
export const BOARD_SIZE = 9;

export function expectedColor(stepNo: number): "black" | "white" {
  return stepNo % 2 === 1 ? "black" : "white";
}

export const COLOR_LABEL: Record<string, string> = {
  black: "黑方",
  white: "白方",
};

export const BOARD_STATUS_LABEL: Record<string, string> = {
  active: "进行中",
  paused: "已暂停",
  ended: "已结束（待批准全谱）",
};

export const POLICY_LABEL: Record<string, string> = {
  time: "时间政策（确认后固定时长释放）",
  steps: "步数政策（始终扣住最新若干步）",
};
