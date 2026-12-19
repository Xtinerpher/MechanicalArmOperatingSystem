import {
  BATCH_STATES,
  COLORS,
  TARGET_STATES,
  VERDICTS,
  type Batch,
  type ControlResult,
  type HistoryPage,
  type Snapshot,
} from "../domain";
import { GatewayError } from "./gateway";

type ObjectValue = Record<string, unknown>;
const fail = (): never => {
  throw new GatewayError("服务响应格式不符合前端接入约定。");
};
function obj(value: unknown): ObjectValue {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as ObjectValue)
    : fail();
}
function str(value: unknown): string {
  return typeof value === "string" ? value : fail();
}
function bool(value: unknown): boolean {
  return typeof value === "boolean" ? value : fail();
}
function num(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fail();
}
function list(value: unknown): unknown[] {
  return Array.isArray(value) ? value : fail();
}
function choice<T extends string>(value: unknown, options: readonly T[]): T {
  return options.includes(value as T) ? (value as T) : fail();
}
function nullable<T>(value: unknown, decode: (v: unknown) => T): T | null {
  return value === null ? null : decode(value);
}
function id(value: unknown): string {
  const s = str(value);
  return s.trim() ? s : fail();
}
function timestamp(value: unknown): string {
  const s = str(value);
  return /(?:Z|[+-]\d{2}:\d{2})$/.test(s) && Number.isFinite(Date.parse(s))
    ? s
    : fail();
}
function integer(value: unknown, minimum = 0): number {
  const n = num(value);
  return Number.isSafeInteger(n) && n >= minimum ? n : fail();
}
const color = (v: unknown) =>
  choice(
    v,
    COLORS.map((c) => c.id),
  );
const phase = (v: unknown) =>
  choice(v, ["observing", "recognizing", "locating", "executing"] as const);

function image(value: unknown) {
  const x = obj(value);
  return {
    url: id(x.url),
    width: integer(x.width, 1),
    height: integer(x.height, 1),
    image_space_id: id(x.image_space_id),
  };
}
function scan(value: unknown): NonNullable<Batch["latest_scan"]> {
  const x = obj(value);
  const detections = list(x.detections).map((value) => {
    const d = obj(value),
      bbox = list(d.bbox_px).map((n) => integer(n, -Number.MAX_SAFE_INTEGER)),
      score = num(d.score);
    if (
      bbox.length !== 4 ||
      bbox[0] >= bbox[2] ||
      bbox[1] >= bbox[3] ||
      score < 0 ||
      score > 1
    )
      fail();
    return {
      detection_id: id(d.detection_id),
      color: color(d.color),
      bbox_px: bbox as [number, number, number, number],
      score,
    };
  });
  if (new Set(detections.map((d) => d.detection_id)).size !== detections.length)
    fail();
  return {
    scan_id: id(x.scan_id),
    captured_at: nullable(x.captured_at, timestamp),
    status: choice(x.status, [
      "OK",
      "CAPTURE_ERROR",
      "INFERENCE_ERROR",
      "IMAGE_SAVE_ERROR",
    ] as const),
    reason: str(x.reason),
    model_version: nullable(x.model_version, str),
    calibration_version: nullable(x.calibration_version, str),
    detections,
    original: nullable(x.original, image),
    annotated: nullable(x.annotated, image),
  };
}
export function decodeBatch(value: unknown): Batch {
  const x = obj(value);
  const expected = list(x.expected_colors).map(color);
  if (
    !expected.length ||
    expected.length > 4 ||
    new Set(expected).size !== expected.length
  )
    fail();
  const targets = list(x.targets).map((value) => {
    const t = obj(value);
    return {
      target_id: id(t.target_id),
      color: color(t.color),
      state: choice(t.state, TARGET_STATES),
      reason: str(t.reason),
      scan_id: nullable(t.scan_id, str),
      command_id: nullable(t.command_id, str),
      recheck_count: nullable(t.recheck_count, (n) => integer(n)),
    };
  });
  if (
    targets.length !== expected.length ||
    new Set(targets.map((t) => t.target_id)).size !== targets.length ||
    new Set(targets.map((t) => t.color)).size !== targets.length ||
    targets.some((t) => !expected.includes(t.color))
  )
    fail();
  const batchId = id(x.batch_id);
  const events = list(x.events).map((value) => {
    const e = obj(value);
    const event = {
      event_id: id(e.event_id),
      batch_id: id(e.batch_id),
      scope: choice(e.scope, ["batch", "target"] as const),
      state: str(e.state),
      occurred_at: timestamp(e.occurred_at),
      reason: str(e.reason),
      phase: nullable(e.phase, phase),
      target_id: nullable(e.target_id, str),
      scan_id: nullable(e.scan_id, str),
      command_id: nullable(e.command_id, str),
    };
    if (
      event.batch_id !== batchId ||
      (event.scope === "target" &&
        !targets.some((t) => t.target_id === event.target_id))
    )
      fail();
    return event;
  });
  // Older records have no visual verdict. Do not infer one from motion completion.
  const attempts = x.attempts === undefined ? undefined : list(x.attempts).map((raw, index) => {
    const a = obj(raw), point = obj(a.pick_mm);
    const attempt = {
      command_id: id(a.command_id), target_id: id(a.target_id), color: color(a.color),
      attempt_no: integer(a.attempt_no, 1), verification: choice(a.verification, VERDICTS),
      clear_count: integer(a.clear_count), phase: str(a.phase), score: nullable(a.score, num),
      pick_mm: {x: num(point.x), y: num(point.y), z: num(point.z)},
      before_scan_id: id(a.before_scan_id), after_scan_id: nullable(a.after_scan_id, id),
    };
    if (!targets.some(t => t.target_id === attempt.target_id && t.color === attempt.color) ||
        attempt.attempt_no !== index + 1 || attempt.clear_count > 2 ||
        (attempt.score !== null && (attempt.score < 0 || attempt.score > 1)) ||
        (attempt.verification === "passed" && (attempt.clear_count !== 2 || !attempt.after_scan_id)) ||
        attempt.after_scan_id === attempt.before_scan_id) fail();
    return attempt;
  });
  if (attempts && (attempts.length > integer(x.max_attempts, 1) ||
      new Set(attempts.map(a => a.command_id)).size !== attempts.length)) fail();
  return {
    ...(attempts && { attempts, max_attempts: integer(x.max_attempts),
      missing_count: integer(x.missing_count), machine_reason: str(x.machine_reason) }),
    batch_id: batchId,
    state: choice(x.state, BATCH_STATES),
    expected_colors: expected,
    started_at: timestamp(x.started_at),
    updated_at: timestamp(x.updated_at),
    phase: nullable(x.phase, phase),
    reason: str(x.reason),
    review_note: str(x.review_note),
    has_anomaly: bool(x.has_anomaly),
    action_detail: str(x.action_detail),
    targets,
    events,
    latest_scan: nullable(x.latest_scan, scan),
  };
}
export function decodeSnapshot(value: unknown): Snapshot {
  const x = obj(value),
    s = obj(x.session),
    r = obj(x.readiness);
  const devices = list(r.devices).map((value) => {
    const d = obj(value);
    return {
      id: choice(d.id, [
        "camera",
        "inference",
        "arm",
        "calibration",
        "storage",
      ] as const),
      ready: bool(d.ready),
      reason: str(d.reason),
    };
  });
  if (
    devices.length !== 5 ||
    new Set(devices.map((d) => d.id)).size !== 5 ||
    (r.ready === true && devices.some((d) => !d.ready))
  )
    fail();
  const readiness = {
    ready: bool(r.ready),
    checked_at: nullable(r.checked_at, timestamp),
    devices,
    placement_instructions: list(r.placement_instructions).map(str),
  };
  if (readiness.ready && !readiness.checked_at) fail();
  if (
    s.role === "controller" &&
    (!s.expires_at || integer(s.heartbeat_interval_ms) <= 0)
  )
    fail();
  return {
    batch: nullable(x.batch, decodeBatch),
    readiness,
    session: {
      session_id: id(s.session_id),
      role: choice(s.role, ["controller", "reader"] as const),
      expires_at: s.expires_at === "" ? "" : timestamp(s.expires_at),
      heartbeat_interval_ms: integer(s.heartbeat_interval_ms, 0),
    },
  };
}
export function decodeHistory(value: unknown): HistoryPage {
  const x = obj(value),
    items = list(x.items).map(decodeBatch);
  const total = integer(x.total),
    page = integer(x.page, 1),
    size = integer(x.page_size, 1);
  if (total < items.length || items.length > size) fail();
  return { items, total, page, page_size: size };
}
export function decodeControl(value: unknown): ControlResult {
  const x = obj(value),
    accepted = bool(x.accepted),
    reason = str(x.reason);
  if (!accepted && !reason.trim()) fail();
  return {
    accepted,
    batch_id: accepted ? id(x.batch_id) : str(x.batch_id),
    state: choice(
      x.state,
      accepted ? BATCH_STATES : ([...BATCH_STATES, ""] as const),
    ),
    reason,
  };
}
export function decodeHeartbeat(value: unknown) {
  const x = obj(value);
  if (!bool(x.accepted))
    throw new GatewayError(str(x.reason) || "控制会话已失效。");
}
