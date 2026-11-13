import type { ControlRequest, HistoryQuery } from "../domain";
import {
  decodeBatch,
  decodeControl,
  decodeHeartbeat,
  decodeHistory,
  decodeSnapshot,
} from "./decode";
import {
  GatewayError,
  UnconfiguredGateway,
  type ConsoleGateway,
} from "./gateway";

export interface HttpConfig {
  routes: {
    snapshot: string;
    history: string;
    batch: string;
    control: string;
    heartbeat: string;
  } | null;
  requestTimeoutMs: number;
  pollIntervalMs: number;
}
export function sameOriginUrl(path: string, origin: string): string {
  const url = new URL(path, origin);
  if (
    url.origin !== new URL(origin).origin ||
    url.username ||
    url.password ||
    !["http:", "https:"].includes(url.protocol)
  ) {
    throw new GatewayError("接口与图片必须使用同源 HTTP 地址。");
  }
  return url.href;
}
export function parseConfig(value: unknown, origin: string): HttpConfig {
  if (!value || typeof value !== "object")
    throw new GatewayError("运行配置格式错误。");
  const x = value as Record<string, unknown>;
  if (
    !Number.isInteger(x.requestTimeoutMs) ||
    Number(x.requestTimeoutMs) < 1 ||
    !Number.isInteger(x.pollIntervalMs) ||
    Number(x.pollIntervalMs) < 1
  )
    throw new GatewayError("查询间隔与请求超时配置无效。");
  if (x.routes === null)
    return {
      routes: null,
      requestTimeoutMs: Number(x.requestTimeoutMs),
      pollIntervalMs: Number(x.pollIntervalMs),
    };
  if (!x.routes || typeof x.routes !== "object")
    throw new GatewayError("接口路径配置无效。");
  const routes = {} as NonNullable<HttpConfig["routes"]>;
  for (const key of [
    "snapshot",
    "history",
    "batch",
    "control",
    "heartbeat",
  ] as const) {
    const route = (x.routes as Record<string, unknown>)[key];
    if (typeof route !== "string" || !route.trim())
      throw new GatewayError("接口路径未完整配置。");
    routes[key] = sameOriginUrl(route, origin);
  }
  return {
    routes,
    requestTimeoutMs: Number(x.requestTimeoutMs),
    pollIntervalMs: Number(x.pollIntervalMs),
  };
}

export class HttpGateway implements ConsoleGateway {
  readonly mode = "http";
  constructor(
    private config: HttpConfig,
    private fetcher: typeof fetch = (...args) => fetch(...args),
  ) {
    if (!config.routes) throw new GatewayError("接口尚未配置。");
  }
  private async request<T>(
    route: keyof NonNullable<HttpConfig["routes"]>,
    decode: (value: unknown) => T,
    options: {
      body?: unknown;
      query?: Record<string, string>;
      sessionId?: string | null;
      mutation?: boolean;
    } = {},
  ): Promise<T> {
    const url = new URL(this.config.routes![route]);
    for (const [key, value] of Object.entries(options.query || {}))
      if (value) url.searchParams.set(key, value);
    const controller = new AbortController();
    const timer = setTimeout(
      () => controller.abort(),
      this.config.requestTimeoutMs,
    );
    try {
      const response = await this.fetcher(url.href, {
        method: options.body === undefined ? "GET" : "POST",
        credentials: "same-origin",
        cache: "no-store",
        redirect: "error",
        signal: controller.signal,
        headers: {
          Accept: "application/json",
          ...(options.body === undefined
            ? {}
            : { "Content-Type": "application/json" }),
          ...(options.sessionId
            ? { "X-Control-Session": options.sessionId }
            : {}),
        },
        ...(options.body === undefined
          ? {}
          : { body: JSON.stringify(options.body) }),
      });
      if (
        !response.headers
          .get("content-type")
          ?.match(/^application\/(?:[\w.-]+\+)?json(?:;|$)/i)
      )
        throw new GatewayError("接口返回了非 JSON 内容。");
      const data: unknown = await response.json();
      // 只有可解析的明确拒绝，才可证明此控制请求未被接受。
      if (route === "control" && !response.ok) {
        const result = decodeControl(data);
        if (!result.accepted) return result as T;
      }
      if (!response.ok)
        throw new GatewayError(`服务请求失败（${response.status}）。`);
      return decode(data);
    } catch (error) {
      const message = controller.signal.aborted
        ? "请求超时。"
        : error instanceof GatewayError
          ? error.message
          : "连接失败。";
      throw new GatewayError(
        options.mutation ? `${message}控制结果待核对，请勿重复提交。` : message,
        !!options.mutation,
      );
    } finally {
      clearTimeout(timer);
    }
  }
  snapshot(sessionId: string | null) {
    return this.request("snapshot", decodeSnapshot, { sessionId });
  }
  history(query: HistoryQuery) {
    return this.request("history", decodeHistory, {
      query: {
        search: query.search.trim(),
        from: query.from,
        to: query.to,
        state: query.state,
        anomaly: query.anomaly ? "true" : "false",
        page: String(query.page),
        page_size: String(query.page_size),
      },
    });
  }
  async batch(batchId: string) {
    const batch = await this.request("batch", decodeBatch, {
      query: { batch_id: batchId },
    });
    if (batch.batch_id !== batchId)
      throw new GatewayError("服务返回的批次编号与请求不一致。");
    return batch;
  }
  control(request: ControlRequest) {
    return this.request("control", decodeControl, {
      body: request,
      mutation: true,
    });
  }
  async heartbeat(batchId: string, sessionId: string) {
    await this.request("heartbeat", decodeHeartbeat, {
      body: { batch_id: batchId, session_id: sessionId },
    });
  }
}

export async function createGateway(): Promise<{
  gateway: ConsoleGateway;
  pollIntervalMs: number;
}> {
  if (new URLSearchParams(location.search).get("demo") === "1") {
    const { DemoGateway } = await import("../demo/gateway");
    return { gateway: new DemoGateway(), pollIntervalMs: 1000 };
  }
  const controller = new AbortController(),
    timer = setTimeout(() => controller.abort(), 6000);
  try {
    const response = await fetch(
      new URL("console-config.json", document.baseURI),
      { cache: "no-store", signal: controller.signal },
    );
    if (
      !response.ok ||
      !response.headers.get("content-type")?.includes("application/json")
    )
      throw new GatewayError("无法读取服务配置。");
    const config = parseConfig(await response.json(), location.origin);
    return {
      gateway: config.routes
        ? new HttpGateway(config)
        : new UnconfiguredGateway(),
      pollIntervalMs: config.pollIntervalMs,
    };
  } finally {
    clearTimeout(timer);
  }
}
