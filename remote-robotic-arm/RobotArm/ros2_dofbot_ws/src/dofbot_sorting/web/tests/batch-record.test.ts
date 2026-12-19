import { afterEach, expect, it, vi } from "vitest";
import { nextTick, ref } from "vue";
import type { ConsoleGateway } from "../src/api/gateway";
import type { Batch } from "../src/domain";
import { exampleBatch } from "../src/demo/fixtures";
import { useBatchRecord } from "../src/composables/useBatchRecord";
import { localDate, formatTime } from "../src/domain";

vi.mock("vue", async (original) => ({
  ...(await original<typeof import("vue")>()),
  onBeforeUnmount: () => {},
}));
afterEach(() => vi.restoreAllMocks());

it("切换记录后丢弃旧响应，历史选择不涉及任何控制接口", async () => {
  const pending = new Map<string, (batch: Batch) => void>();
  const gateway = {
    batch: vi.fn(
      (id: string) => new Promise<Batch>((resolve) => pending.set(id, resolve)),
    ),
  } as unknown as ConsoleGateway;
  const id = ref("a"),
    model = useBatchRecord(gateway, id);
  id.value = "b";
  await nextTick();
  pending.get("b")!({ ...exampleBatch(), batch_id: "b" });
  await nextTick();
  pending.get("a")!({ ...exampleBatch(), batch_id: "a" });
  await nextTick();
  expect(model.record.value?.batch_id).toBe("b");
  expect(model.loading.value).toBe(false);
});
it("详情响应编号不一致时明确报错，关闭选择清空旧内容", async () => {
  const gateway = {
    batch: vi.fn(async () => exampleBatch()),
  } as unknown as ConsoleGateway;
  const id = ref("wrong"),
    model = useBatchRecord(gateway, id);
  await nextTick();
  await nextTick();
  expect(model.error.value).toContain("编号与请求不一致");
  expect(model.record.value).toBeNull();
  id.value = "";
  await nextTick();
  expect(model.loading.value).toBe(false);
  expect(model.error.value).toBe("");
});
it("日期与显示时间遵循上海时区，跨UTC日期边界不跟随浏览器时区", () => {
  expect(localDate("2026-11-19T17:15:00Z")).toBe("2026-11-20");
  expect(formatTime("2026-11-19T17:15:00Z", true)).toBe("2026-11-20 01:15:00");
  expect(formatTime("bad")).toBe("时间不可用");
});
