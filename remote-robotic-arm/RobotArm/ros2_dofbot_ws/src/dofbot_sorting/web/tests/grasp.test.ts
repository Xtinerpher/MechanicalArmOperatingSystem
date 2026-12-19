import { describe, expect, it } from "vitest";
import { exampleBatch } from "../src/demo/fixtures";
import { decodeBatch } from "../src/api/decode";
import { controlPayload, graspLabel } from "../src/domain";

const batch = exampleBatch();
const attempt = {
  attempt_no: 1, color: "blue", command_id: "sort-1", target_id: batch.targets[2].target_id,
  phase: "gripping", verification: "moving", score: 0.98, pick_mm: {x: 1.2, y: 228, z: 0},
  before_scan_id: "scan1", after_scan_id: null, clear_count: 0,
};
const data = { ...batch, machine_reason: "", missing_count: 0, max_attempts: 8, attempts: [attempt] };

describe("抓取反馈", () => {
  it("选择或报读顺序不影响请求中的颜色集合", () => {
    expect(controlPayload("start", ["blue", "red"], "", "page").expected_colors).toEqual(["red", "blue"]);
  });
  it("仅第二次复核通过后显示成功", () => {
    const current = decodeBatch(data).attempts![0];
    expect(graspLabel(current)).toBe("正在夹取");
    expect(graspLabel({ ...current, verification: "checking", clear_count: 1 })).toBe("视觉复核 1/2");
    expect(graspLabel({ ...current, verification: "passed", clear_count: 2 })).toBe("抓取成功");
    expect(graspLabel({ ...current, verification: "visible" })).toBe("抓后仍检出");
  });
  it("拒绝错误目标、重复尝试和没有两帧证据的成功响应", () => {
    for (const attempts of [[{...attempt, color:"red"}], [attempt, attempt], [{...attempt, verification:"passed"}]])
      expect(() => decodeBatch({...data, attempts})).toThrow();
  });
  it("历史动作记录不会补造视觉复核", () => {
    expect(decodeBatch(batch).attempts).toBeUndefined();
  });
});
