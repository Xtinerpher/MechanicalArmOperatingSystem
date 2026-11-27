import type {
  Batch,
  ControlRequest,
  ControlResult,
  HistoryPage,
  HistoryQuery,
  Snapshot,
} from "../domain";

export interface ConsoleGateway {
  readonly mode: "http" | "demo" | "unconfigured";
  snapshot(sessionId: string | null): Promise<Snapshot>;
  cameraPreview?(signal: AbortSignal): Promise<{ image: Blob; updatedAt: string }>;
  motionDisplay?(batchId: string, signal: AbortSignal): Promise<unknown>;
  history(query: HistoryQuery): Promise<HistoryPage>;
  batch(batchId: string): Promise<Batch>;
  control(request: ControlRequest): Promise<ControlResult>;
  heartbeat(batchId: string, sessionId: string): Promise<void>;
  claim?(): Promise<void>;
  release?(): Promise<void>;
  resolve?(request: ControlRequest): Promise<ControlResult>;
}

export class GatewayError extends Error {
  constructor(
    message: string,
    public readonly uncertain = false,
    public readonly status?: number,
  ) {
    super(message);
    this.name = "GatewayError";
  }
}

export class UnconfiguredGateway implements ConsoleGateway {
  readonly mode = "unconfigured";
  private unavailable(): never {
    throw new GatewayError("服务接口尚未配置，设备状态待确认。");
  }
  async snapshot(): Promise<Snapshot> {
    return this.unavailable();
  }
  async history(): Promise<HistoryPage> {
    return this.unavailable();
  }
  async batch(): Promise<Batch> {
    return this.unavailable();
  }
  async control(): Promise<ControlResult> {
    return this.unavailable();
  }
  async heartbeat(): Promise<void> {
    return this.unavailable();
  }
}
