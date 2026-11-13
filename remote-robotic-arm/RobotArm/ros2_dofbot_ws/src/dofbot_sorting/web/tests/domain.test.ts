import { describe, expect, it } from "vitest";
import {
  countResults,
  controlPayload,
  filterHistory,
  hasAnomaly,
  uniqueEvents,
  validColors,
} from "../src/domain";
import { exampleBatch, exampleHistory } from "../src/demo/fixtures";
import { decodeBatch, decodeControl, decodeSnapshot } from "../src/api/decode";
import { DemoGateway } from "../src/demo/gateway";

describe("批次和目标语义", () => {
  it("按目标最终结果统计，重复编号不累加，待处理不计入", () => {
    const batch = exampleBatch();
    batch.targets.push({ ...batch.targets[0] });
    expect(countResults(batch.targets)).toEqual({
      completed: 2,
      failed: 0,
      skipped: 0,
      unknown: 0,
    });
  });
  it("关闭后的未知记录仍属异常，仅跳过不自动列为异常", () => {
    expect(hasAnomaly(exampleHistory()[1])).toBe(true);
    expect(hasAnomaly(exampleHistory()[0])).toBe(false);
  });
  it("事件重复去重，目标统计不依赖事件数量", () => {
    const batch = exampleBatch();
    expect(uniqueEvents([...batch.events, ...batch.events])).toHaveLength(2);
    expect(countResults(batch.targets).completed).toBe(2);
  });
  it("颜色不可重复且必须一至四种", () => {
    expect(validColors(["red", "red"])).toBe(false);
    expect(validColors([])).toBe(false);
    expect(validColors(["purple"])).toBe(false);
    expect(validColors(["red", "blue"])).toBe(true);
  });
  it("历史支持编号时间状态异常筛选及分页", () => {
    const query = {
      search: "",
      from: "",
      to: "",
      state: "" as const,
      anomaly: true,
      page: 1,
      page_size: 1,
    };
    const first = filterHistory(exampleHistory(), query);
    expect(first.total).toBe(2);
    expect(first.items[0].batch_id).toBe("20261105-002");
    expect(
      filterHistory(exampleHistory(), { ...query, page: 2 }).items[0].batch_id,
    ).toBe("20261104-004");
    expect(
      filterHistory(exampleHistory(), {
        ...query,
        anomaly: false,
        from: "2026-11-04",
        to: "2026-11-04",
      }).total,
    ).toBe(4);
    expect(
      filterHistory(exampleHistory(), {
        ...query,
        anomaly: false,
        search: "20261105-003",
      }).total,
    ).toBe(1);
    expect(() =>
      filterHistory([], { ...query, from: "2026-11-05", to: "2026-11-04" }),
    ).toThrow("开始日期");
  });
  it("控制只发送相应操作字段，不凭前端创建正式批次编号", () => {
    expect(controlPayload("start", ["red"], "ignored", "session")).toEqual({
      action: "start",
      request_id: expect.stringMatching(/^[a-f0-9]{32}$/),
      expected_colors: ["red"],
      batch_id: "",
      session_id: "session",
      review_note: "",
    });
    expect(
      controlPayload("close_review", [], "batch", "session", "  现场检查  ")
        .review_note,
    ).toBe("现场检查");
    expect(() =>
      controlPayload("close_review", [], "batch", "session", "   "),
    ).toThrow();
    expect(() => controlPayload("stop", [], "", "session")).toThrow();
  });
});
describe("数据格式校验", () => {
  it("接受有符号框和采集失败的空时间", () => {
    const batch = exampleBatch();
    batch.latest_scan!.detections[0].bbox_px = [-2, -1, 20, 40];
    batch.latest_scan!.captured_at = null;
    expect(decodeBatch(batch).latest_scan!.captured_at).toBeNull();
  });
  it("接受无租约只读状态，拒绝缺失租约的控制身份", async () => {
    const value = await new DemoGateway().snapshot();
    value.session = {
      ...value.session,
      role: "reader",
      expires_at: "",
      heartbeat_interval_ms: 0,
    };
    expect(decodeSnapshot(value).session.role).toBe("reader");
    value.session.role = "controller";
    expect(() => decodeSnapshot(value)).toThrow();
  });
  it("保留同色多个候选与低置信度，框须为有效整数半开区间", () => {
    const batch = exampleBatch();
    expect(decodeBatch(batch).latest_scan!.detections).toHaveLength(3);
    batch.latest_scan!.detections[0].bbox_px = [100, 20, 90, 40];
    expect(() => decodeBatch(batch)).toThrow();
  });
  it("拒绝批次未知状态和不完整目标集合", () => {
    expect(() =>
      decodeBatch({ ...exampleBatch(), state: "unknown" }),
    ).toThrow();
    expect(() => decodeBatch({ ...exampleBatch(), targets: [] })).toThrow();
  });
  it("不接受声称接受却缺失编号的控制结果", () => {
    expect(() =>
      decodeControl({
        accepted: true,
        batch_id: "",
        state: "running",
        reason: "",
      }),
    ).toThrow();
    expect(() =>
      decodeControl({ accepted: false, batch_id: "", state: "", reason: "" }),
    ).toThrow();
  });
});
describe("隔离演示", () => {
  it("新批次按选择创建稳定目标，空图和零完成，不重复启动", async () => {
    const gateway = new DemoGateway();
    gateway.setScenario("ready");
    const request = controlPayload(
      "start",
      ["red", "yellow"],
      "",
      "demo-browser-session",
    );
    expect((await gateway.control(request)).accepted).toBe(true);
    const snapshot = decodeSnapshot(await gateway.snapshot());
    expect(snapshot.batch!.targets).toHaveLength(2);
    expect(snapshot.batch!.latest_scan).toBeNull();
    expect(countResults(snapshot.batch!.targets).completed).toBe(0);
    expect((await gateway.control(request)).accepted).toBe(false);
  });
  it("停止保持中间态，关闭异常不抹掉未知，拒绝只读控制", async () => {
    const gateway = new DemoGateway();
    expect(
      (
        await gateway.control(
          controlPayload("stop", [], "20261105-004", "demo-browser-session"),
        )
      ).state,
    ).toBe("stopping");
    gateway.setScenario("review");
    await gateway.control(
      controlPayload(
        "close_review",
        [],
        "20261105-004",
        "demo-browser-session",
        "已现场检查",
      ),
    );
    const batch = (await gateway.snapshot()).batch!;
    expect(batch.state).toBe("stopped");
    expect(countResults(batch.targets).unknown).toBe(1);
    expect(hasAnomaly(batch)).toBe(true);
    gateway.setRole("reader");
    expect(
      (
        await gateway.control(
          controlPayload("start", ["red"], "", "demo-browser-session"),
        )
      ).accepted,
    ).toBe(false);
  });
});
