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
  private credential(): string | null {
    try { return sessionStorage.getItem("sorting-page-token"); } catch { return null; }
  }
  private setCredential(sid: string, token: string) {
    try { sessionStorage.setItem("sorting-control-session", sid); sessionStorage.setItem("sorting-page-token", token); } catch { /* server remains authoritative */ }
  }
  private async bootstrap() {
    const token = this.credential();
    const response = await this.fetcher(new URL("/api/v1/session", location.origin).href, {
      headers: token ? { Authorization: `Bearer ${token}`, Accept: "application/json" } : { Accept: "application/json" },
      credentials: "same-origin", cache: "no-store",
    });
    if (!response.ok) throw new GatewayError("无法建立页面身份。");
    const data = await response.json() as Record<string, unknown>;
    const session = (data.session && typeof data.session === "object" ? data.session : {}) as Record<string, unknown>;
    const sid = typeof session.session_id === "string" ? session.session_id : "";
    const pageToken = typeof data.page_token === "string" ? data.page_token : token || "";
    if (!sid || !pageToken) throw new GatewayError("页面身份响应缺少凭据。");
    this.setCredential(sid, pageToken);
    return sid;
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
          ...(this.credential() ? { Authorization: `Bearer ${this.credential()}` } : {}),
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
    return this.bootstrap().then((sid) => this.request("snapshot", decodeSnapshot, { sessionId: sid }));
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
  async claim() { const sid = await this.bootstrap(); await this.requestPath(`/api/v1/session/claim`, sid); }
  async release() { const sid = await this.bootstrap(); await this.requestPath(`/api/v1/session/release`, sid); }
  async resolve(request: ControlRequest) { return this.requestPath(`/api/v1/control-requests/${request.request_id}/resolve`, request.session_id, request, true); }
  private async requestPath(path: string, sessionId: string, body?: unknown, decodeResult = false): Promise<any> {
    const response = await this.fetcher(new URL(path, location.origin).href, { method: body ? "POST" : "POST", credentials: "same-origin", cache: "no-store", headers: { Accept: "application/json", "Content-Type": "application/json", Authorization: `Bearer ${this.credential()}`, Origin: location.origin }, ...(body ? { body: JSON.stringify(body) } : {}) });
    const data = await response.json();
    if (!response.ok && !decodeResult) throw new GatewayError("控制权请求未被接受。");
    return decodeResult ? decodeControl(data) : undefined;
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
