import {
  controlPayload,
  filterHistory,
  isActive,
  type Batch,
  type ControlRequest,
  type HistoryQuery,
  type Session,
  type Snapshot,
} from "../domain";
import { GatewayError, type ConsoleGateway } from "../api/gateway";
import { decodeBatch } from "../api/decode";
import { exampleBatch, exampleHistory, exampleReadiness } from "./fixtures";

export type DemoScenario =
  | "running"
  | "ready"
  | "stopping"
  | "review"
  | "offline"
  | "finished"
  | "stopped";
export class DemoGateway implements ConsoleGateway {
  readonly mode = "demo";
  private current: Batch | null = exampleBatch();
  private old = exampleHistory();
  private role: Session["role"] = "controller";
  private offline = false;
  constructor() {
    try {
      const saved = localStorage.getItem("sorting-demo-batch");
      if (saved) this.current = decodeBatch(JSON.parse(saved));
    } catch {
      /* 演示缓存损坏时使用明确标注的示例，不影响真实模式。 */
    }
  }
  private save() {
    try {
      if (this.current)
        localStorage.setItem(
          "sorting-demo-batch",
          JSON.stringify(this.current),
        );
      else localStorage.removeItem("sorting-demo-batch");
    } catch {
      /* 演示可以无存储运行。 */
    }
  }
  setRole(role: Session["role"]) {
    this.role = role;
  }
  setScenario(scenario: DemoScenario) {
    this.offline = scenario === "offline";
    if (scenario === "ready") this.current = null;
    else if (scenario === "review")
      this.current = exampleBatch(undefined, "needs_review", [
        "completed",
        "completed",
        "unknown",
        "pending",
      ]);
    else if (scenario === "finished")
      this.current = exampleBatch(undefined, "completed_with_skips", [
        "completed",
        "completed",
        "completed",
        "skipped",
      ]);
    else if (scenario === "stopped")
      this.current = exampleBatch(undefined, "stopped", [
        "completed",
        "completed",
        "completed",
        "skipped",
      ]);
    else
      this.current = exampleBatch(
        undefined,
        scenario === "stopping" ? "stopping" : "running",
      );
    this.save();
  }
  async snapshot(): Promise<Snapshot> {
    if (this.offline) throw new GatewayError("连接中断，当前状态待确认。");
    const readiness = exampleReadiness();
    if (this.current?.state === "needs_review") {
      readiness.ready = false;
      readiness.devices[2] = {
        id: "arm",
        ready: false,
        reason: "须现场检查当前姿态。",
      };
    }
    return structuredClone({
      batch: this.current,
      readiness,
      session: {
        session_id: "demo-browser-session",
        role: this.role,
        expires_at: new Date(Date.now() + 60_000).toISOString(),
        heartbeat_interval_ms: 2000,
      },
    });
  }
  async motionDisplay(batchId: string) {
    const batch = this.current;
    const target = batch?.targets.find((item) => item.state === "processing");
    if (!batch || batch.batch_id !== batchId || !target) return null;
    const poses = [[70, 112, 70, 113, 90, 55], [116, 128, 52, 97, 100, 75]];
    const duration = 5200;
    const elapsed = performance.now();
    const stage = Math.floor(elapsed / duration) % poses.length;
    return {
      command_id: target.command_id || "demo-motion",
      target_id: target.target_id,
      pick_mm: { x: -54, y: 150, z: 15 },
      batch_state: batch.state,
      target_state: target.state,
      state: batch.state,
      mode: "demo",
      stage,
      stage_ms: elapsed % duration,
      steps: poses.map((angles_deg) => ({ angles_deg, duration_ms: duration, phase: "transfer" })),
      readback: { angles_deg: poses[1 - stage] },
    };
  }
  async history(query: HistoryQuery) {
    return structuredClone(
      filterHistory(
        this.current ? [this.current, ...this.old] : this.old,
        query,
      ),
    );
  }
  async batch(id: string) {
    const found = [this.current, ...this.old].find((b) => b?.batch_id === id);
    if (!found) throw new GatewayError("未找到该批次。");
    return structuredClone(found);
  }
  async control(request: ControlRequest) {
    if (this.offline)
      throw new GatewayError("连接中断，控制结果待核对。", true);
    const deny = (reason: string) => ({
      accepted: false,
      batch_id: "",
      state: "" as const,
      reason,
    });
    if (
      this.role !== "controller" ||
      request.session_id !== "demo-browser-session"
    )
      return deny("当前页面只读。");
    try {
      controlPayload(
        request.action,
        request.expected_colors,
        request.batch_id,
        request.session_id,
        request.review_note,
      );
    } catch (error) {
      return deny((error as Error).message);
    }
    if (request.action === "start") {
      if (isActive(this.current)) return deny("当前批次尚未结束。");
      if (this.current) this.old.unshift(this.current);
      const b = exampleBatch(`demo-batch-${Date.now()}`);
      b.started_at = new Date().toISOString();
      b.updated_at = b.started_at;
      b.expected_colors = [...request.expected_colors];
      b.targets = request.expected_colors.map((color, i) => ({
        target_id: `${b.batch_id}-target-${i + 1}`,
        color,
        state: "pending",
        reason: "等待首次识别。",
        scan_id: null,
        command_id: null,
        recheck_count: 0,
      }));
      b.latest_scan = null;
      b.events = [];
      b.phase = "observing";
      b.action_detail = "等待姿态确认";
      this.current = b;
    } else {
      if (!this.current || request.batch_id !== this.current.batch_id)
        return deny("批次编号不匹配。");
      if (request.action === "stop") {
        if (this.current.state !== "running")
          return deny("当前状态不能请求停止。");
        this.current.state = "stopping";
        this.current.action_detail = "等待当前动作结束";
      } else {
        if (this.current.state !== "needs_review")
          return deny("只有需人工确认批次可关闭。");
        this.current.state = "stopped";
        this.current.review_note = request.review_note.trim();
        this.current.phase = null;
        this.current.targets = this.current.targets.map((t) =>
          t.state === "pending"
            ? { ...t, state: "skipped", reason: "异常关闭时尚未执行。" }
            : t,
        );
        this.current.has_anomaly = true;
      }
    }
    this.save();
    return {
      accepted: true,
      batch_id: this.current!.batch_id,
      state: this.current!.state,
      reason: "",
    };
  }
  async heartbeat() {
    if (this.offline || this.role !== "controller")
      throw new GatewayError("控制连接已失效。");
  }
}
