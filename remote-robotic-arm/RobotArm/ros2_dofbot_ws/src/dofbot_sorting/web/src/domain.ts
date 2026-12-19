export const COLORS = [
  { id: "red", name: "红色", category: "有害垃圾", classId: "harmful" },
  { id: "green", name: "绿色", category: "厨余垃圾", classId: "kitchen" },
  { id: "blue", name: "蓝色", category: "可回收物", classId: "recyclable" },
  { id: "yellow", name: "黄色", category: "其他垃圾", classId: "other" },
] as const;
export type Color = (typeof COLORS)[number]["id"];
export const BATCH_STATES = [
  "running",
  "stopping",
  "completed",
  "completed_with_skips",
  "stopped",
  "needs_review",
] as const;
export type BatchState = (typeof BATCH_STATES)[number];
export const TARGET_STATES = [
  "pending",
  "processing",
  "completed",
  "failed",
  "skipped",
  "unknown",
] as const;
export type TargetState = (typeof TARGET_STATES)[number];
export type Phase = "observing" | "recognizing" | "locating" | "executing";
export type ImageKind = "original" | "annotated";
export type Tone = "neutral" | "active" | "success" | "warning" | "danger";
export const BATCH_LABELS: Record<BatchState, [string, Tone]> = {
  running: ["运行中", "active"],
  stopping: ["停止中", "warning"],
  completed: ["已完成", "success"],
  completed_with_skips: ["完成，含跳过", "warning"],
  stopped: ["已停止", "neutral"],
  needs_review: ["需人工确认", "danger"],
};
export const TARGET_LABELS: Record<TargetState, string> = {
  pending: "待处理",
  processing: "处理中",
  completed: "动作完成",
  failed: "失败",
  skipped: "已跳过",
  unknown: "结果未知",
};
export const PHASE_LABELS: Record<Phase, string> = {
  observing: "观察",
  recognizing: "识别",
  locating: "定位",
  executing: "执行",
};
export interface Target {
  target_id: string;
  color: Color;
  state: TargetState;
  reason: string;
  scan_id: string | null;
  command_id: string | null;
  recheck_count: number | null;
}
export interface Detection {
  detection_id: string;
  color: Color;
  bbox_px: [number, number, number, number];
  score: number;
}
export interface ImageInfo {
  url: string;
  width: number;
  height: number;
  image_space_id: string;
}
export interface Scan {
  scan_id: string;
  captured_at: string | null;
  status: "OK" | "CAPTURE_ERROR" | "INFERENCE_ERROR" | "IMAGE_SAVE_ERROR";
  reason: string;
  model_version: string | null;
  calibration_version: string | null;
  detections: Detection[];
  original: ImageInfo | null;
  annotated: ImageInfo | null;
}
export interface BatchEvent {
  event_id: string;
  batch_id: string;
  scope: "batch" | "target";
  state: string;
  target_id: string | null;
  scan_id: string | null;
  command_id: string | null;
  occurred_at: string;
  reason: string;
  phase: Phase | null;
}
export const VERDICTS = ["moving", "checking", "passed", "visible", "unknown", "failed", "cancelled"] as const;
export interface GraspAttempt {
  command_id: string;
  target_id: string;
  color: Color;
  attempt_no: number;
  verification: typeof VERDICTS[number];
  clear_count: number;
  phase: string;
  score: number | null;
  pick_mm: { x: number; y: number; z: number };
  before_scan_id: string;
  after_scan_id: string | null;
}
export function motionLabel(phase: string) {
  const labels: Record<string, string> = {
    approaching: "接近目标", gripping: "夹取", lifting: "抬升",
    transferring: "转移", releasing: "释放", returning_to_observe: "返回观察位",
  };
  return labels[phase] || phase;
}
export function graspLabel(attempt: GraspAttempt) {
  return {
    moving: attempt.phase ? `正在${motionLabel(attempt.phase)}` : "等待执行反馈",
    checking: `视觉复核 ${attempt.clear_count}/2`, passed: "抓取成功",
    visible: "抓后仍检出", unknown: "结果待核对", failed: "动作失败", cancelled: "未执行",
  }[attempt.verification];
}
export interface Batch {
  attempts?: GraspAttempt[];
  max_attempts?: number;
  missing_count?: number;
  machine_reason?: string;
  batch_id: string;
  state: BatchState;
  expected_colors: Color[];
  started_at: string;
  updated_at: string;
  phase: Phase | null;
  action_detail: string;
  reason: string;
  review_note: string;
  has_anomaly: boolean;
  targets: Target[];
  events: BatchEvent[];
  latest_scan: Scan | null;
}
export interface Readiness {
  ready: boolean;
  checked_at: string | null;
  devices: {
    id: "camera" | "inference" | "arm" | "calibration" | "storage";
    ready: boolean;
    reason: string;
  }[];
  placement_instructions: string[];
}
export interface Session {
  session_id: string;
  role: "controller" | "reader";
  expires_at: string;
  heartbeat_interval_ms: number;
}
export interface Snapshot {
  batch: Batch | null;
  readiness: Readiness;
  session: Session;
}
export interface HistoryQuery {
  search: string;
  from: string;
  to: string;
  state: BatchState | "";
  anomaly: boolean;
  page: number;
  page_size: number;
}
export interface HistoryPage {
  items: Batch[];
  total: number;
  page: number;
  page_size: number;
}
export interface ControlRequest {
  request_id: string;
  action: "start" | "stop" | "close_review";
  expected_colors: Color[];
  batch_id: string;
  session_id: string;
  review_note: string;
}
export interface ControlResult {
  accepted: boolean;
  batch_id: string;
  state: BatchState | "";
  reason: string;
}

/** 后期三维只消费回读值；当前页面不绘制未经核验的模型姿态。 */
export interface JointReadback {
  sampled_at: string;
  joints: { joint_id: string; angle_rad: number }[];
  source: "measured";
  model_version: string;
}

export const colorInfo = (color: Color) => COLORS.find((c) => c.id === color)!;
export const isActive = (batch: Batch | null) =>
  !!batch && ["running", "stopping", "needs_review"].includes(batch.state);
export function countResults(targets: Target[]) {
  const counts = { completed: 0, failed: 0, skipped: 0, unknown: 0 };
  // 完整快照应保持唯一；此处也防止重复记录使统计超过实际目标数。
  const unique = new Map(targets.map((t) => [t.target_id, t]));
  for (const target of unique.values()) {
    if (target.state in counts) counts[target.state as keyof typeof counts]++;
  }
  return counts;
}
export function hasAnomaly(batch: Batch) {
  return (
    batch.has_anomaly ||
    batch.state === "needs_review" ||
    batch.targets.some((t) => ["failed", "unknown"].includes(t.state))
  );
}
export function uniqueEvents(events: BatchEvent[]) {
  return [...new Map(events.map((e) => [e.event_id, e])).values()].sort(
    (a, b) =>
      Date.parse(b.occurred_at) - Date.parse(a.occurred_at) ||
      b.event_id.localeCompare(a.event_id),
  );
}
export function validColors(value: readonly string[]): value is Color[] {
  return (
    value.length >= 1 &&
    value.length <= 4 &&
    new Set(value).size === value.length &&
    value.every((c) => COLORS.some((x) => x.id === c))
  );
}
export function filterHistory(
  batches: Batch[],
  query: HistoryQuery,
): HistoryPage {
  if (query.from && query.to && query.from > query.to)
    throw new Error("开始日期不能晚于结束日期。");
  const items = batches
    .filter(
      (b) =>
        (!query.search ||
          b.batch_id.toLowerCase().includes(query.search.toLowerCase())) &&
        (!query.from || localDate(b.started_at) >= query.from) &&
        (!query.to || localDate(b.started_at) <= query.to) &&
        (!query.state || b.state === query.state) &&
        (!query.anomaly || hasAnomaly(b)),
    )
    .sort((a, b) => Date.parse(b.started_at) - Date.parse(a.started_at));
  return {
    items: items.slice(
      (query.page - 1) * query.page_size,
      query.page * query.page_size,
    ),
    total: items.length,
    page: query.page,
    page_size: query.page_size,
  };
}
export function localDate(value: string) {
  const parts = new Intl.DateTimeFormat("en", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(new Date(value));
  const part = (type: string) => parts.find((p) => p.type === type)?.value;
  return `${part("year")}-${part("month")}-${part("day")}`;
}
export function formatTime(value?: string | null, full = false) {
  if (!value) return "尚无记录";
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return "时间不可用";
  const time = date.toLocaleTimeString("zh-CN", {
    hour12: false,
    timeZone: "Asia/Shanghai",
  });
  return full ? `${localDate(value)} ${time}` : time;
}
export function controlPayload(
  action: ControlRequest["action"],
  colors: Color[],
  batchId: string,
  sessionId: string,
  note = "",
): ControlRequest {
  if (!sessionId) throw new Error("控制会话未确认。");
  if (action === "start" && !validColors(colors))
    throw new Error("请选择一至四种不同颜色。");
  if (action !== "start" && !batchId) throw new Error("批次编号缺失。");
  if (action === "close_review" && !note.trim())
    throw new Error("处理说明不能为空。");
  return {
    request_id: Array.from(crypto.getRandomValues(new Uint8Array(16)), (n) =>
      n.toString(16).padStart(2, "0"),
    ).join(""),
    action,
    expected_colors: action === "start" ? COLORS.map((c) => c.id).filter((id) => colors.includes(id)) : [],
    batch_id: action === "start" ? "" : batchId,
    session_id: sessionId,
    review_note: action === "close_review" ? note.trim() : "",
  };
}
