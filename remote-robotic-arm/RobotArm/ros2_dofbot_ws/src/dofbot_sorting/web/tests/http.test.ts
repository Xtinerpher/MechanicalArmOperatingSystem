import { describe, expect, it, vi } from "vitest";
import { HttpGateway, parseConfig, sameOriginUrl } from "../src/api/http";
import { UnconfiguredGateway } from "../src/api/gateway";
import { controlPayload } from "../src/domain";

const origin = "http://localhost:4173";
const config = () =>
  parseConfig(
    {
      requestTimeoutMs: 25,
      pollIntervalMs: 1000,
      routes: {
        snapshot: "/test/snapshot",
        history: "/test/history",
        batch: "/test/batch",
        control: "/test/control",
        heartbeat: "/test/heartbeat",
      },
    },
    origin,
  );
const json = (value: unknown, status = 200) =>
  new Response(JSON.stringify(value), {
    status,
    headers: { "Content-Type": "application/json" },
  });
describe("HTTP 接入边界", () => {
  it("默认未配置时不发送请求", async () => {
    const gateway = new UnconfiguredGateway();
    await expect(gateway.snapshot()).rejects.toThrow("尚未配置");
    await expect(gateway.control()).rejects.toThrow("尚未配置");
  });
  it("路径和图片不允许外部来源或凭据", () => {
    expect(() => sameOriginUrl("https://elsewhere.test/a", origin)).toThrow();
    expect(() =>
      sameOriginUrl("http://user:password@localhost:4173/a", origin),
    ).toThrow();
    expect(() =>
      parseConfig(
        {
          ...config(),
          routes: { ...config().routes, control: "https://elsewhere.test" },
        },
        origin,
      ),
    ).toThrow();
  });
  it("控制拒绝展示原因，HTTP 成功不代表接受", async () => {
    const fetcher = vi.fn(async (_url: unknown, init?: RequestInit) =>
      json({
        request_id: JSON.parse(String(init?.body)).request_id,
        accepted: false,
        batch_id: "",
        state: "",
        reason: "设备未就绪",
      }),
    );
    const gateway = new HttpGateway(config(), fetcher);
    expect(
      (await gateway.control(controlPayload("start", ["red"], "", "session")))
        .accepted,
    ).toBe(false);
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
  it("明确 HTTP 拒绝仍读取接受字段和原因", async () => {
    const gateway = new HttpGateway(
      config(),
      vi.fn(async (_url: unknown, init?: RequestInit) =>
        json(
          {
            request_id: JSON.parse(String(init?.body)).request_id,
            accepted: false,
            batch_id: "",
            state: "",
            reason: "只读页面",
          },
          409,
        ),
      ),
    );
    expect(
      (await gateway.control(controlPayload("stop", [], "batch", "session")))
        .reason,
    ).toBe("只读页面");
  });
  it("控制网络失败只发送一次且结果标为不确定", async () => {
    const fetcher = vi.fn(async () => {
      throw new Error("socket reset");
    });
    const gateway = new HttpGateway(config(), fetcher);
    await expect(
      gateway.control(controlPayload("start", ["red"], "", "session")),
    ).rejects.toMatchObject({ uncertain: true });
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
  it("控制超时不自动重发", async () => {
    const fetcher = vi.fn(
      (_url: unknown, init?: RequestInit) =>
        new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () =>
            reject(new Error("aborted")),
          );
        }),
    );
    await expect(
      new HttpGateway(config(), fetcher).control(
        controlPayload("start", ["red"], "", "session"),
      ),
    ).rejects.toMatchObject({ uncertain: true });
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
  it("拒绝 API 回退 HTML，控制响应解析失败也保留不确定结果", async () => {
    const gateway = new HttpGateway(
      config(),
      vi.fn(
        async () =>
          new Response("<html>app</html>", {
            headers: { "Content-Type": "text/html" },
          }),
      ),
    );
    await expect(gateway.snapshot(null)).rejects.toThrow("非 JSON");
    await expect(
      gateway.control(controlPayload("start", ["red"], "", "session")),
    ).rejects.toMatchObject({ uncertain: true });
  });
  it("只转发明确浏览器会话并拒绝错误归属响应", async () => {
    const fetcher = vi.fn(async (_url: unknown, _init?: RequestInit) =>
      json({ accepted: false, reason: "会话已失效" }),
    );
    await expect(
      new HttpGateway(config(), fetcher).heartbeat("batch", "session"),
    ).rejects.toThrow("会话已失效");
    const init = fetcher.mock.calls[0][1] as RequestInit;
    expect(JSON.parse(init.body as string)).toEqual({
      batch_id: "batch",
      session_id: "session",
    });
  });
  it("先建立身份，以 Bearer 申请与释放控制权", async () => {
    const fetcher = vi.fn(async (url: unknown, init?: RequestInit) => {
      if (String(url).endsWith("/session"))
        return json({
          session: { session_id: "page" },
          page_token: "test-token",
        });
      expect((init?.headers as Record<string, string>).Authorization).toBe(
        "Bearer test-token",
      );
      return json({ accepted: true, reason: "" });
    });
    const gateway = new HttpGateway(config(), fetcher);
    await gateway.claim();
    await gateway.release();
    expect(
      fetcher.mock.calls.map((c) => new URL(String(c[0])).pathname),
    ).toEqual([
      "/api/v1/session",
      "/api/v1/session/claim",
      "/api/v1/session/release",
    ]);
  });
  it("超时核对先查询，仅未找到时收敛，绝不重发原控制", async () => {
    const request = controlPayload("start", ["red"], "", "page");
    const result = {
      request_id: request.request_id,
      accepted: false,
      batch_id: "",
      state: "",
      reason: "未受理",
    };
    const fetcher = vi.fn(async (url: unknown, init?: RequestInit) => {
      if (String(url).endsWith("/session"))
        return json({
          session: { session_id: "page" },
          page_token: "test-token",
        });
      if (init?.method === "GET")
        return json({
          request_id: request.request_id,
          resolution: "not_found",
        });
      expect(JSON.parse(String(init?.body))).toEqual(request);
      return json({
        request_id: request.request_id,
        resolution: "rejected",
        result,
      });
    });
    expect(
      (await new HttpGateway(config(), fetcher).resolve(request)).accepted,
    ).toBe(false);
    expect(
      fetcher.mock.calls.map((c) => new URL(String(c[0])).pathname),
    ).toEqual([
      "/api/v1/session",
      `/api/v1/control-requests/${request.request_id}`,
      `/api/v1/control-requests/${request.request_id}/resolve`,
    ]);
  });
  it("已受理只查询，并拒绝嵌套回执编号错配", async () => {
    const request = controlPayload("start", ["red"], "", "page");
    let wrong = false;
    const fetcher = vi.fn(async (url: unknown) =>
      String(url).endsWith("/session")
        ? json({ session: { session_id: "page" }, page_token: "test-token" })
        : json({
            request_id: request.request_id,
            resolution: "accepted",
            result: {
              request_id: wrong ? "other" : request.request_id,
              accepted: true,
              batch_id: "batch",
              state: "running",
              reason: "",
            },
          }),
    );
    const gateway = new HttpGateway(config(), fetcher);
    expect((await gateway.resolve(request)).accepted).toBe(true);
    expect(fetcher).toHaveBeenCalledTimes(2);
    wrong = true;
    await expect(gateway.resolve(request)).rejects.toThrow("编号不一致");
  });
});
