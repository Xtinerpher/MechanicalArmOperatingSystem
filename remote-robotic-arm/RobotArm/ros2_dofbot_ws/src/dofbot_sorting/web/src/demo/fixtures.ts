import {
  COLORS,
  type Batch,
  type Readiness,
  type Scan,
  type TargetState,
} from "../domain";

export const exampleReadiness = (): Readiness => ({
  ready: true,
  checked_at: "2026-11-05T14:32:18+08:00",
  devices: ["camera", "inference", "arm", "calibration", "storage"].map(
    (id) => ({
      id: id as Readiness["devices"][number]["id"],
      ready: true,
      reason: "",
    }),
  ),
  placement_instructions: [
    "按现场说明放在有效工作区内，并保持规定朝向。",
    "积木静止、分离、无遮挡、不堆叠。",
    "运行中不要移动或新增积木。",
  ],
});
export function exampleScan(scope = "004"): Scan {
  return {
    scan_id: `demo-scan-${scope}-03`,
    captured_at: "2026-11-05T14:32:16+08:00",
    status: "OK",
    reason: "",
    model_version: "demo-model-v1",
    calibration_version: "demo-calibration-v1",
    original: {
      url: "./demo-original.svg",
      width: 800,
      height: 600,
      image_space_id: "demo-camera-800x600",
    },
    annotated: {
      url: "./demo-annotated.svg",
      width: 800,
      height: 600,
      image_space_id: "demo-calibrated-800x600",
    },
    detections: [
      {
        detection_id: "d1",
        color: "blue",
        bbox_px: [174, 203, 321, 349],
        score: 0.96,
      },
      {
        detection_id: "d2",
        color: "yellow",
        bbox_px: [455, 320, 598, 463],
        score: 0.91,
      },
      {
        detection_id: "d3",
        color: "blue",
        bbox_px: [542, 141, 650, 249],
        score: 0.41,
      },
    ],
  };
}
export function exampleBatch(
  id = "20261105-004",
  state: Batch["state"] = "running",
  result: TargetState[] = ["completed", "completed", "processing", "pending"],
): Batch {
  const scope = id.slice(-3),
    scan = exampleScan(scope);
  const reason = (s: TargetState) =>
    ({
      completed: "动作序列已结束。",
      unknown: "执行反馈超时，须现场核对。",
      failed: "执行端返回失败，须现场核对。",
      skipped:
        state === "completed_with_skips"
          ? "专门复查 1 次后仍未可靠检出。"
          : "流程停止时尚未执行。",
      pending: "等待处理。",
      processing: "当前动作：转移。",
    })[s];
  return {
    batch_id: id,
    state,
    expected_colors: COLORS.map((c) => c.id),
    started_at: `2026-11-${id.slice(6, 8)}T14:${scope === "004" ? "31" : scope === "003" ? "24" : "18"}:02+08:00`,
    updated_at: "2026-11-05T14:32:18+08:00",
    phase: state === "running" || state === "stopping" ? "executing" : null,
    action_detail: state === "running" ? "蓝色目标转移" : "",
    reason: state === "needs_review" ? "执行反馈超时，蓝色目标结果未知。" : "",
    review_note: "",
    has_anomaly: result.some((s) => s === "unknown" || s === "failed"),
    targets: COLORS.map((c, i) => ({
      target_id: `demo-target-${scope}-${i + 1}`,
      color: c.id,
      state: result[i],
      reason: reason(result[i]),
      scan_id: scan.scan_id,
      command_id:
        result[i] === "pending" ? null : `demo-command-${scope}-${i + 1}`,
      recheck_count:
        result[i] === "skipped" && state === "completed_with_skips" ? 1 : 0,
    })),
    latest_scan: scan,
    events: [
      {
        event_id: `demo-event-${scope}-017`,
        batch_id: id,
        scope: "target",
        target_id: `demo-target-${scope}-3`,
        state: result[2],
        command_id: `demo-command-${scope}-3`,
        scan_id: scan.scan_id,
        occurred_at: "2026-11-05T14:32:17+08:00",
        reason: reason(result[2]),
        phase: "executing",
      },
      {
        event_id: `demo-event-${scope}-016`,
        batch_id: id,
        scope: "batch",
        target_id: null,
        state,
        command_id: null,
        scan_id: scan.scan_id,
        occurred_at: "2026-11-05T14:32:16+08:00",
        reason: "已取得新的识别结果。",
        phase: "recognizing",
      },
    ],
  };
}
export const exampleHistory = () => [
  exampleBatch("20261105-003", "completed_with_skips", [
    "completed",
    "completed",
    "completed",
    "skipped",
  ]),
  exampleBatch("20261105-002", "stopped", [
    "completed",
    "unknown",
    "skipped",
    "skipped",
  ]),
  exampleBatch("20261105-001", "completed", [
    "completed",
    "completed",
    "completed",
    "completed",
  ]),
  exampleBatch("20261104-004", "needs_review", [
    "completed",
    "failed",
    "skipped",
    "pending",
  ]),
  exampleBatch("20261104-003", "completed", [
    "completed",
    "completed",
    "completed",
    "completed",
  ]),
  exampleBatch("20261104-002", "stopped", [
    "completed",
    "skipped",
    "skipped",
    "skipped",
  ]),
  exampleBatch("20261104-001", "completed", [
    "completed",
    "completed",
    "completed",
    "completed",
  ]),
];
