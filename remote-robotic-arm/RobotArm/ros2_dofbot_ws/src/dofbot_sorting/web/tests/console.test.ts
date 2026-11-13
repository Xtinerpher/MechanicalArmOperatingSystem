import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { DemoGateway } from "../src/demo/gateway";
import { GatewayError, type ConsoleGateway } from "../src/api/gateway";
import { controlPayload, type ControlResult } from "../src/domain";
import { useConsole } from "../src/composables/useConsole";

vi.mock("vue", async (original) => ({
  ...(await original<typeof import("vue")>()),
  onMounted: () => {},
  onBeforeUnmount: () => {},
}));

beforeEach(() => {
  vi.useFakeTimers();
  const values = new Map<string, string>();
  vi.stubGlobal("sessionStorage", {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => values.set(key, value),
    removeItem: (key: string) => values.delete(key),
  });
  vi.stubGlobal("navigator", {});
});
afterEach(() => {
  vi.clearAllTimers();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

async function fixture() {
  const demo = new DemoGateway();
  demo.setScenario("ready");
  const snapshot = await demo.snapshot();
  snapshot.session.expires_at = new Date(Date.now() + 60000).toISOString();
  const gateway: ConsoleGateway = {
    mode: "http",
    snapshot: vi.fn(async () => snapshot),
    history: vi.fn(async () => ({
      items: [],
      total: 0,
      page: 1,
      page_size: 3,
    })),
    batch: vi.fn(),
    control: vi.fn(),
    heartbeat: vi.fn(),
    claim: vi.fn(),
    resolve: vi.fn(),
  };
  return { gateway, snapshot };
}

it("正常请求尚在传输时，轮询不得提前调用收敛接口", async () => {
  const { gateway } = await fixture();
  const model = useConsole(gateway, 1000);
  await model.refresh();
  await model.claim();
  let complete!: (result: ControlResult) => void;
  gateway.control = vi.fn(
    () =>
      new Promise<ControlResult>((resolve) => {
        complete = resolve;
      }),
  );
  const control = model.control("start", ["red"]);
  await model.refresh();
  expect(gateway.resolve).not.toHaveBeenCalled();
  expect(model.busy.value).toBe(true);
  complete({ accepted: false, batch_id: "", state: "", reason: "设备未就绪" });
  await control;
  expect(sessionStorage.getItem("sorting-pending-control")).toBeNull();
});

it("原请求核对失败时仍读取状态，保留原编号且禁止新控制", async () => {
  const request = controlPayload("start", ["red"], "", "page");
  sessionStorage.setItem("sorting-pending-control", JSON.stringify(request));
  const { gateway } = await fixture();
  gateway.resolve = vi.fn(async () => {
    throw new GatewayError("核对暂不可用", true);
  });
  const model = useConsole(gateway, 1000);
  await model.refresh();
  expect(gateway.snapshot).toHaveBeenCalledTimes(1);
  expect(model.connected.value).toBe(true);
  expect(model.uncertain.value).toBe(true);
  expect(model.canControl.value).toBe(false);
  expect(
    JSON.parse(sessionStorage.getItem("sorting-pending-control")!).request_id,
  ).toBe(request.request_id);
  expect(gateway.control).not.toHaveBeenCalled();
});

it("重载恢复只核对原请求，明确拒绝后清除待核对状态", async () => {
  const request = controlPayload("start", ["red"], "", "page");
  sessionStorage.setItem("sorting-pending-control", JSON.stringify(request));
  const { gateway } = await fixture();
  gateway.resolve = vi.fn(
    async (): Promise<ControlResult> => ({
      accepted: false,
      batch_id: "",
      state: "",
      reason: "尚未受理，已阻止迟到提交",
    }),
  );
  const model = useConsole(gateway, 1000);
  await model.refresh();
  expect(gateway.resolve).toHaveBeenCalledWith(request);
  expect(gateway.control).not.toHaveBeenCalled();
  expect(model.uncertain.value).toBe(false);
  expect(sessionStorage.getItem("sorting-pending-control")).toBeNull();
});
