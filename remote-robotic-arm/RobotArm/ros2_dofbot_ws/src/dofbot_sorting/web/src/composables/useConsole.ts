import {
  computed,
  onBeforeUnmount,
  onMounted,
  ref,
  shallowRef,
  watch,
} from "vue";
import {
  controlPayload,
  isActive,
  type Batch,
  type Color,
  type ControlRequest,
  type Snapshot,
} from "../domain";
import { GatewayError, type ConsoleGateway } from "../api/gateway";

const pendingKey = "sorting-pending-control";
function saved(): ControlRequest | null {
  try {
    const value = JSON.parse(sessionStorage.getItem(pendingKey) || "null");
    return value &&
      typeof value.request_id === "string" &&
      typeof value.session_id === "string" &&
      ["start", "stop", "close_review"].includes(value.action)
      ? value
      : null;
  } catch {
    return null;
  }
}
function retain(request: ControlRequest | null) {
  try {
    request
      ? sessionStorage.setItem(pendingKey, JSON.stringify(request))
      : sessionStorage.removeItem(pendingKey);
  } catch {
    /* The current page also retains its original request in memory. */
  }
}

export function useConsole(gateway: ConsoleGateway, pollIntervalMs: number) {
  const snapshot = shallowRef<Snapshot | null>(null),
    recent = shallowRef<Batch[]>([]);
  const connected = ref(false),
    loading = ref(true),
    busy = ref(false),
    localControl = ref(false);
  const error = ref(""),
    connectionError = ref("");
  const originalRequest = shallowRef<ControlRequest | null>(
    gateway.mode === "http" ? saved() : null,
  );
  const uncertain = ref(!!originalRequest.value);
  // A start is unresolved until its original request has an authoritative result.
  const startDecision = ref<string | null | undefined>(
    originalRequest.value?.action === "start" ? undefined : null,
  );
  const pendingResult = ref<{
    action: ControlRequest["action"];
    batch_id: string;
  } | null>(null);
  const active = computed(() => snapshot.value?.batch || null);
  const canControl = computed(
    () =>
      connected.value &&
      localControl.value &&
      !busy.value &&
      !uncertain.value &&
      !pendingResult.value &&
      snapshot.value?.session.role === "controller" &&
      Date.parse(snapshot.value.session.expires_at) > Date.now(),
  );
  let disposed = false,
    suspended = false,
    life = 0;
  let polling: ReturnType<typeof setTimeout> | undefined,
    heartbeat: ReturnType<typeof setTimeout> | undefined;
  let reading: Promise<void> | null = null,
    heartbeatReading = false,
    claiming = false;
  let historyRequest = 0;
  let releaseLock: (() => void) | undefined;

  function unlock() {
    releaseLock?.();
    releaseLock = undefined;
    localControl.value = false;
  }
  async function acquireLocalControl(): Promise<boolean> {
    if (localControl.value) return true;
    if (disposed || suspended) return false;
    if (!navigator.locks) {
      // HTTP LAN pages have no Web Locks. Their fresh server identity prevents
      // an unrelated page from reusing control; pending reconciliation stays read-only.
      localControl.value = gateway.mode === "demo" || !originalRequest.value;
      return localControl.value;
    }
    const epoch = life;
    return new Promise<boolean>((resolve) => {
      void navigator.locks
        .request(
          "sorting-console-control",
          { ifAvailable: true },
          async (lock) => {
            if (!lock || disposed || suspended || epoch !== life) {
              resolve(false);
              return;
            }
            localControl.value = true;
            resolve(true);
            await new Promise<void>((done) => {
              releaseLock = done;
            });
          },
        )
        .catch(() => resolve(false));
    });
  }
  async function refreshRecent() {
    const request = ++historyRequest;
    try {
      const result = await gateway.history({
        search: "",
        from: "",
        to: "",
        state: "",
        anomaly: false,
        page: 1,
        page_size: 3,
      });
      if (disposed || request !== historyRequest) return;
      recent.value = active.value
        ? [
            active.value,
            ...result.items.filter(
              (b) => b.batch_id !== active.value!.batch_id,
            ),
          ].slice(0, 3)
        : result.items;
    } catch {
      /* Retain old history when a query fails. */
    }
  }
  async function reconcile() {
    const request = originalRequest.value;
    if (!request || !gateway.resolve) return;
    const result = await gateway.resolve(request);
    if (disposed) return;
    originalRequest.value = null;
    uncertain.value = false;
    retain(null);
    if (request.action === "start")
      startDecision.value = result.accepted ? result.batch_id : null;
    if (result.accepted) {
      error.value = "";
      pendingResult.value = {
        action: request.action,
        batch_id: result.batch_id,
      };
    } else error.value = result.reason;
  }
  function refresh(): Promise<void> {
    if (claiming) return Promise.resolve();
    if (reading) return reading;
    const epoch = life;
    reading = (async () => {
      try {
        // Reconciliation queries the original id, then blocks late acceptance
        // only if no decision exists. It never repeats a start or stop.
        if (uncertain.value && !busy.value) {
          try {
            await reconcile();
          } catch (e) {
            error.value = (e as Error).message;
          }
        }
        const next = await gateway.snapshot(null);
        if (disposed || suspended || epoch !== life) return;
        snapshot.value = next;
        connected.value = true;
        connectionError.value = "";
        const pending = pendingResult.value;
        if (
          pending &&
          next.batch?.batch_id === pending.batch_id &&
          (pending.action === "start" ||
            (pending.action === "stop" && next.batch.state !== "running") ||
            (pending.action === "close_review" &&
              next.batch.state === "stopped"))
        )
          pendingResult.value = null;
        if (next.session.role !== "controller") unlock();
        if (next.batch)
          recent.value = [
            next.batch,
            ...recent.value.filter((b) => b.batch_id !== next.batch!.batch_id),
          ].slice(0, 3);
      } catch (e) {
        if (!disposed && epoch === life) {
          connected.value = false;
          connectionError.value = (e as Error).message;
        }
      } finally {
        reading = null;
        loading.value = false;
      }
    })();
    return reading;
  }
  async function claim() {
    if (
      busy.value ||
      uncertain.value ||
      gateway.mode !== "http" ||
      !gateway.claim
    )
      return;
    busy.value = true;
    error.value = "";
    try {
      await reading;
      claiming = true;
      if (!(await acquireLocalControl()))
        throw new Error("另一个标签页正在持有控制权。");
      await gateway.claim();
      claiming = false;
      await refresh();
    } catch (e) {
      error.value = (e as Error).message;
      unlock();
    } finally {
      claiming = false;
      busy.value = false;
    }
  }
  async function release() {
    if (!canControl.value || isActive(active.value) || !gateway.release) return;
    busy.value = true;
    try {
      await gateway.release();
      unlock();
      await refresh();
    } catch (e) {
      error.value = (e as Error).message;
    } finally {
      busy.value = false;
    }
  }
  function heartbeatLoop() {
    clearTimeout(heartbeat);
    heartbeat = undefined;
    const session = snapshot.value?.session;
    if (
      disposed ||
      suspended ||
      heartbeatReading ||
      !connected.value ||
      !localControl.value ||
      session?.role !== "controller" ||
      session.heartbeat_interval_ms <= 0
    )
      return;
    const epoch = life;
    heartbeat = setTimeout(async () => {
      if (
        disposed ||
        suspended ||
        epoch !== life ||
        !connected.value ||
        !localControl.value
      )
        return;
      const current = snapshot.value?.session;
      if (
        current?.role !== "controller" ||
        Date.parse(current.expires_at) <= Date.now()
      )
        return;
      heartbeatReading = true;
      try {
        await gateway.heartbeat(
          isActive(active.value) ? active.value!.batch_id : "",
          current.session_id,
        );
      } catch (e) {
        connected.value = false;
        connectionError.value = (e as Error).message;
      } finally {
        heartbeatReading = false;
      }
      if (epoch === life) heartbeatLoop();
    }, session.heartbeat_interval_ms);
  }
  function pollLoop() {
    clearTimeout(polling);
    if (disposed || suspended) return;
    polling = setTimeout(async () => {
      await refresh();
      void refreshRecent();
      pollLoop();
    }, pollIntervalMs);
  }
  async function control(
    action: ControlRequest["action"],
    colors: Color[] = [],
    note = "",
  ) {
    if (!canControl.value) return false;
    if (
      action === "start" &&
      (isActive(active.value) || !snapshot.value?.readiness.ready)
    ) {
      error.value = "当前状态不允许启动。";
      return false;
    }
    if (action === "stop" && active.value?.state !== "running") return false;
    if (action === "close_review" && active.value?.state !== "needs_review")
      return false;
    let request: ControlRequest;
    try {
      request = controlPayload(
        action,
        colors,
        active.value?.batch_id || "",
        snapshot.value!.session.session_id,
        note,
      );
    } catch (e) {
      error.value = (e as Error).message;
      return false;
    }
    if (action === "start") startDecision.value = undefined;
    busy.value = true;
    error.value = "";
    if (gateway.mode === "http") {
      originalRequest.value = request;
      retain(request);
    }
    try {
      const result = await gateway.control(request);
      if (disposed) return false;
      originalRequest.value = null;
      retain(null);
      uncertain.value = false;
      if (action === "start")
        startDecision.value = result.accepted ? result.batch_id : null;
      if (result.accepted)
        pendingResult.value = { action, batch_id: result.batch_id };
      else error.value = result.reason;
      await reading;
      await refresh();
      void refreshRecent();
      return result.accepted;
    } catch (e) {
      error.value = (e as Error).message;
      if (e instanceof GatewayError && e.uncertain) {
        uncertain.value = true;
        connected.value = false;
      } else {
        if (action === "start") startDecision.value = null;
        originalRequest.value = null;
        retain(null);
      }
      return false;
    } finally {
      busy.value = false;
    }
  }
  function suspend() {
    suspended = true;
    life++;
    clearTimeout(polling);
    clearTimeout(heartbeat);
    unlock();
  }
  async function start() {
    suspended = false;
    await refresh();
    if (disposed || suspended) return;
    if (
      gateway.mode === "demo" ||
      (navigator.locks && snapshot.value?.session.role === "controller")
    )
      await acquireLocalControl();
    void refreshRecent();
    pollLoop();
    heartbeatLoop();
  }
  function resume() {
    if (!disposed) void start();
  }
  onMounted(() => {
    void start();
    window.addEventListener("pagehide", suspend);
    window.addEventListener("pageshow", resume);
  });
  watch(
    [
      connected,
      localControl,
      () => snapshot.value?.session.role,
      () => active.value?.batch_id,
      () => active.value?.state,
    ],
    heartbeatLoop,
  );
  onBeforeUnmount(() => {
    disposed = true;
    suspend();
    window.removeEventListener("pagehide", suspend);
    window.removeEventListener("pageshow", resume);
  });
  return {
    snapshot,
    recent,
    active,
    connected,
    loading,
    busy,
    localControl,
    canControl,
    error,
    connectionError,
    uncertain,
    pendingResult,
    startDecision,
    refresh,
    refreshRecent,
    control,
    claim,
    release,
  };
}
