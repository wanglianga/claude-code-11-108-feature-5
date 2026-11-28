export interface Player {
  id: number;
  code: string;
  name: string;
  club: string;
  seed: number;
  carry_in: number;
  points?: number;
}

export interface Meta {
  tournament: { id: number; name: string };
  round: { id: number; number: number; status: string } | null;
  players: number;
  current_round_games: { total: number; confirmed: number };
}

export interface CurrentRound {
  tournament: { id: number; name: string };
  round: {
    id: number;
    number: number;
    status: string;
    approved_label: string | null;
    approved_explanation: string | null;
    cost_diff: number | null;
    cost_club: number | null;
    game_counts: { total: number; bye: number; confirmed: number };
  };
  attendance: { player_id: number; code: string; name: string; club: string }[];
}

export interface Candidate {
  games: [number, number][];
  bye: number | null;
  total_diff: number;
  same_club: number;
  label: string;
  explanation: string;
}

export interface GamePlayer {
  id: number;
  code: string;
  name: string;
  club: string;
  seed: number;
}

export interface Report {
  reporter_type: string;
  result: string;
  reporter_name: string;
  created_at: string;
}

export interface Game {
  id: number;
  round_id: number;
  round_number: number;
  table_no: number;
  is_bye: boolean;
  status: string;
  result: string | null;
  result_source: string | null;
  p1_confirmed: boolean;
  p2_confirmed: boolean;
  player1: GamePlayer | null;
  player2: GamePlayer | null;
  reports: Report[];
  note?: string | null;
}

export interface BreakdownItem {
  kind: string;
  label: string;
  points: number | null;
  round: number | null;
  pending: boolean;
}

export interface StandingRow {
  rank: number;
  player: Player;
  points: number;
  bye_count: number;
  current_table: number | string | null;
  breakdown: BreakdownItem[];
}

export interface AttendanceRow {
  player_id: number;
  status: string;
  code: string;
  name: string;
  club: string;
}

export interface EventRow {
  id: number;
  ts: string;
  actor: string;
  action: string;
  detail: Record<string, unknown>;
}

export interface AuthState {
  token: string;
  role: string;
  name: string;
}

export interface BoardMove {
  step_no: number;
  color: "black" | "white";
  coord: string;
  confirmed_at: string;
  confirmed?: boolean;
  note?: string | null;
  revised?: boolean;
  revision_count?: number;
  public?: boolean;
}

export interface BoardRevision {
  step_no: number;
  old_coord: string;
  new_coord: string;
  reason: string;
  was_public?: boolean;
  revised_at: string;
}

export interface StaffBoard {
  game_id: number;
  board_id: number;
  size: number;
  table_no: number;
  round_number: number;
  player1: GamePlayer | null;
  player2: GamePlayer | null;
  game_status: string;
  policy: "time" | "steps";
  delay_seconds: number;
  hold_last: number;
  board_status: "active" | "paused" | "ended";
  pause_reason: string | null;
  paused_at: string | null;
  full_released: boolean;
  released_at: string | null;
  total_steps: number;
  confirmed_continuous: number;
  visible_count: number;
  server_time: string;
  moves: BoardMove[];
  revisions: BoardRevision[];
  note?: string | null;
}

export interface PublicBoard {
  game_id: number;
  board_id: number;
  size: number;
  table_no: number;
  round_number: number;
  player1: GamePlayer | null;
  player2: GamePlayer | null;
  game_status: string;
  policy: "time" | "steps";
  delay_seconds: number;
  hold_last: number;
  board_status: string;
  pause_reason: string | null;
  full_released: boolean;
  visible_count: number;
  max_replay: number;
  replay_at: number;
  has_more: boolean;
  next_release_at: string | null;
  server_time: string;
  moves: BoardMove[];
  revisions: BoardRevision[];
}

export interface PublicBoardItem {
  game_id: number;
  table_no: number;
  round_number: number;
  player1: GamePlayer | null;
  player2: GamePlayer | null;
  board_status: string;
  policy: "time" | "steps";
  visible_count: number;
  full_released: boolean;
  pause_reason: string | null;
}

export interface PublicBoardList {
  round_number: number;
  boards: PublicBoardItem[];
}
