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
  private token: string | null = null;
  private sid = "";
  private identity: Promise<string> | null = null;
  private origin: string;

  constructor(
    private config: HttpConfig,
    private fetcher: typeof fetch = (...args) => fetch(...args),
  ) {
    if (!config.routes) throw new GatewayError("接口尚未配置。");
    this.origin = new URL(config.routes.snapshot).origin;
    try {
      if (
        (typeof navigator !== "undefined" && navigator.locks) ||
        sessionStorage.getItem("sorting-pending-control")
      )
        this.token = sessionStorage.getItem("sorting-page-token");
    } catch {
      /* credentials remain in memory */
    }
  }

  private async request<T>(
    path: string,
    decode: (value: unknown) => T,
    options: {
      body?: unknown;
      query?: Record<string, string>;
      mutation?: boolean;
      deviceControl?: boolean;
      allowRefusal?: boolean;
      signal?: AbortSignal;
    } = {},
  ): Promise<T> {
    const url = new URL(sameOriginUrl(path, this.origin));
    for (const [key, value] of Object.entries(options.query || {}))
      if (value) url.searchParams.set(key, value);
    const controller = new AbortController();
    const abort = () => controller.abort();
    if (options.signal?.aborted) abort();
    else options.signal?.addEventListener("abort", abort, { once: true });
    const timer = setTimeout(
      () => controller.abort(),
      options.deviceControl ? 20000 : this.config.requestTimeoutMs,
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
          ...(this.token ? { Authorization: `Bearer ${this.token}` } : {}),
          ...(options.body === undefined
            ? {}
            : { "Content-Type": "application/json" }),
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
      if (!response.ok && !(options.allowRefusal && response.status === 409))
        throw new GatewayError(
          `服务请求失败（${response.status}）。`,
          false,
          response.status,
        );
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
        error instanceof GatewayError ? error.status : undefined,
      );
    } finally {
      clearTimeout(timer);
      options.signal?.removeEventListener("abort", abort);
    }
  }

  async cameraPreview(signal: AbortSignal) {
    const response = await this.fetcher(sameOriginUrl("/api/v1/camera/preview", this.origin), {
      credentials: "same-origin",
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.any([signal, AbortSignal.timeout(this.config.requestTimeoutMs)]),
      headers: this.token ? { Authorization: `Bearer ${this.token}` } : undefined,
    });
    const updatedAt = response.headers.get("X-Frame-Updated-At");
    if (!response.ok || response.headers.get("content-type") !== "image/jpeg" ||
        !updatedAt || !Number.isFinite(Date.parse(updatedAt)))
      throw new GatewayError("实时相机不可用。");
    return { image: await response.blob(), updatedAt };
  }

  async motionDisplay(batchId: string, signal: AbortSignal) {
    return this.request("/api/v1/workbench/motion", (data) => data, {
      query: { batch_id: batchId },
      signal,
    });
  }

  private async bootstrap(): Promise<string> {
    if (this.sid) return this.sid;
    if (this.identity) return this.identity;
    this.identity = this.request("/api/v1/session", (value) => {
      const data = value as {
        session?: { session_id?: unknown };
        page_token?: unknown;
      };
      if (
        typeof data?.session?.session_id !== "string" ||
        !data.session.session_id
      )
        throw new GatewayError("页面身份响应无效。");
      if (typeof data.page_token === "string") this.token = data.page_token;
      if (!this.token) throw new GatewayError("页面身份缺少凭据。");
      this.sid = data.session.session_id;
      try {
        sessionStorage.setItem("sorting-page-token", this.token);
        sessionStorage.setItem("sorting-control-session", this.sid);
      } catch {
        /* page memory retains credentials */
      }
      return this.sid;
    }).finally(() => {
      this.identity = null;
    });
    return this.identity;
  }

  async snapshot(_sessionId: string | null) {
    try {
      await this.bootstrap();
      return await this.request(this.config.routes!.snapshot, decodeSnapshot);
    } catch (error) {
      let pending = true;
      try {
        pending = !!sessionStorage.getItem("sorting-pending-control");
      } catch {
        /* Retain identity when pending state cannot be checked. */
      }
      if (!(error instanceof GatewayError) || error.status !== 403 || pending)
        throw error;
      this.sid = "";
      this.token = null;
      await this.bootstrap();
      return this.request(this.config.routes!.snapshot, decodeSnapshot);
    }
  }
  history(query: HistoryQuery) {
    return this.request(this.config.routes!.history, decodeHistory, {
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
    const batch = await this.request(this.config.routes!.batch, decodeBatch, {
      query: { batch_id: batchId },
    });
    if (batch.batch_id !== batchId)
      throw new GatewayError("服务返回的批次编号与请求不一致。");
    return batch;
  }
  control(request: ControlRequest) {
    return this.request(
      this.config.routes!.control,
      (value) => {
        if (
          (value as { request_id?: unknown })?.request_id !== request.request_id
        )
          throw new GatewayError("控制回执编号不一致。");
        return decodeControl(value);
      },
      { body: request, mutation: true, allowRefusal: true },
    );
  }
  deviceStatus() {
    return this.request('/api/v1/device', (value) => {
      const { sample, event } = value as { sample: { angles: number[]; target: number[] } | null; event: string };
      if (typeof event !== 'string' || (sample !== null && ![sample.angles, sample.target].every(
        a => Array.isArray(a) && a.length === 6 && a.every(Number.isFinite)))) throw new Error('无效回读');
      return { sample, event };
    });
  }
  deviceControl(action: 'inspect' | 'recover', ticket: string) {
    return this.request('/api/v1/device', (value) => {
      const result = value as { accepted: boolean; request_id: string; reason: string };
      if (typeof result.accepted !== 'boolean' || typeof result.request_id !== 'string' ||
          typeof result.reason !== 'string') throw new Error('无效设备响应');
      return result;
    }, { body: { action, ticket, confirmed: action === 'recover' }, mutation: true, deviceControl: true });
  }
  async claim() {
    if (typeof navigator !== "undefined" && !navigator.locks) {
      this.sid = "";
      this.token = null;
    }
    await this.bootstrap();
    try {
      await this.request("/api/v1/session/claim", decodeHeartbeat, {
        body: {},
        allowRefusal: true,
      });
    } catch (error) {
      if (
        !(error instanceof Error) ||
        !error.message.includes("page identity expired")
      )
        throw error;
      this.sid = "";
      this.token = null;
      await this.bootstrap();
      await this.request("/api/v1/session/claim", decodeHeartbeat, {
        body: {},
        allowRefusal: true,
      });
    }
  }
  async release() {
    await this.bootstrap();
    await this.request("/api/v1/session/release", decodeHeartbeat, {
      body: {},
      allowRefusal: true,
    });
  }
  async resolve(request: ControlRequest) {
    await this.bootstrap();
    const decodeDecision = (value: unknown) => {
      const x = value as {
        request_id?: unknown;
        resolution?: unknown;
        result?: unknown;
      };
      if (
        x?.request_id !== request.request_id ||
        !["accepted", "rejected", "not_found"].includes(String(x.resolution))
      )
        throw new GatewayError("控制结果仍待核对。", true);
      if (x.resolution === "not_found") return null;
      if (
        (x.result as { request_id?: unknown })?.request_id !==
        request.request_id
      )
        throw new GatewayError("控制回执编号不一致。", true);
      const result = decodeControl(x.result);
      if (result.accepted !== (x.resolution === "accepted"))
        throw new GatewayError("控制结果仍待核对。", true);
      return result;
    };
    const path = `/api/v1/control-requests/${encodeURIComponent(request.request_id)}`;
    const known = await this.request(path, decodeDecision);
    if (known) return known;
    // Resolve blocks late acceptance; it never submits the original action again.
    const resolved = await this.request(path + "/resolve", decodeDecision, {
      body: request,
      mutation: true,
    });
    if (!resolved) throw new GatewayError("控制结果仍待核对。", true);
    return resolved;
  }
  async heartbeat(batchId: string, sessionId: string) {
    await this.request(this.config.routes!.heartbeat, decodeHeartbeat, {
      body: { batch_id: batchId, session_id: sessionId },
      allowRefusal: true,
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
