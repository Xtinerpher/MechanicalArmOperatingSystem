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

const sessionKey = "sorting-control-session";
const uncertainKey = "sorting-pending-control";
function stored(key: string) {
  try {
    return sessionStorage.getItem(key);
  } catch {
    return null;
  }
}
function store(key: string, value: string | null) {
  try {
    if (value === null) sessionStorage.removeItem(key);
    else sessionStorage.setItem(key, value);
  } catch {
    /* 本地存储不可用时仍由服务端核验会话。 */
  }
}

export function useConsole(gateway: ConsoleGateway, pollIntervalMs: number) {
  const snapshot = shallowRef<Snapshot | null>(null),
    recent = shallowRef<Batch[]>([]);
  const connected = ref(false),
    loading = ref(true),
    busy = ref(false),
    localControl = ref(false);
  const connectionError = ref("");
  const error = ref(""),
    uncertain = ref(gateway.mode === "http" && !!stored(uncertainKey));
  const pendingResult = ref<{
    action: ControlRequest["action"];
    batch_id: string;
  } | null>(null);
  if (gateway.mode === "http") {
    try {
      const saved = JSON.parse(stored(uncertainKey) || "null");
      if (
        saved?.accepted &&
        ["start", "stop", "close_review"].includes(saved.action) &&
        typeof saved.batch_id === "string" &&
        saved.batch_id
      ) {
        pendingResult.value = {
          action: saved.action,
          batch_id: saved.batch_id,
        };
        uncertain.value = false;
      }
    } catch {
      /* 无法解释的控制记录继续保持待核对。 */
    }
  }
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
  const sessionId = () => (gateway.mode === "demo" ? null : stored(sessionKey));
  let disposed = false,
    suspended = false,
    heartbeatReading = false,
    recentRequest = 0,
    epoch = 0,
    poll: ReturnType<typeof setTimeout> | undefined,
    heartbeat: ReturnType<typeof setTimeout> | undefined;
  let reading: Promise<void> | null = null,
    releaseLock: (() => void) | undefined;
  let lockRequested = false,
    life = 0;

  function acquireLocalControl() {
    if (lockRequested || disposed || suspended || !navigator.locks) return;
    const capturedLife = life;
    lockRequested = true;
    // Web Locks 是同源标签防重入手段，服务端仍必须验证控制归属。
    void navigator.locks
      .request(
        "sorting-console-control",
        { ifAvailable: true },
        async (lock) => {
          if (!lock || disposed || suspended || capturedLife !== life) return;
          localControl.value = true;
          await new Promise<void>((resolve) => {
            releaseLock = resolve;
          });
          localControl.value = false;
        },
      )
      .catch(() => {
        localControl.value = false;
      });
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
      !active.value ||
      !isActive(active.value)
    )
      return;
    const capturedLife = life;
    heartbeat = setTimeout(async () => {
      heartbeat = undefined;
      if (disposed || suspended || capturedLife !== life) return;
      const currentSession = snapshot.value?.session;
      if (
        currentSession?.role !== "controller" ||
        !localControl.value ||
        !connected.value ||
        !isActive(active.value) ||
        Date.parse(currentSession.expires_at) <= Date.now()
      )
        return;
      heartbeatReading = true;
      try {
        await gateway.heartbeat(
          active.value!.batch_id,
          currentSession.session_id,
        );
      } catch (e) {
        if (!disposed && !suspended && capturedLife === life) {
          connected.value = false;
          connectionError.value = (e as Error).message;
        }
      } finally {
        heartbeatReading = false;
      }
      if (!disposed && capturedLife === life) heartbeatLoop();
    }, session.heartbeat_interval_ms);
  }
  async function refreshRecent() {
    const request = ++recentRequest;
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
      if (!disposed && request === recentRequest) {
        const current = active.value;
        recent.value = current
          ? [
              current,
              ...result.items.filter((b) => b.batch_id !== current.batch_id),
            ].slice(0, 3)
          : result.items;
      }
    } catch {
      /* 历史查询失败不能把旧数据伪装成空记录，也不覆盖监控错误。 */
    }
  }
  function refresh(): Promise<void> {
    if (reading) return reading;
    const readEpoch = epoch;
    reading = (async () => {
      try {
        const next = await gateway.snapshot(sessionId());
        if (disposed || suspended || readEpoch !== epoch) return;
        snapshot.value = next;
        connected.value = true;
        const pending = pendingResult.value;
        if (
          pending &&
          next.batch?.batch_id === pending.batch_id &&
          (pending.action === "start" ||
            (pending.action === "stop" && next.batch.state !== "running") ||
            (pending.action === "close_review" &&
              next.batch.state === "stopped"))
        ) {
          pendingResult.value = null;
          if (gateway.mode === "http") store(uncertainKey, null);
        }
        connectionError.value = "";
        if (gateway.mode === "http") store(sessionKey, next.session.session_id);
        if (next.batch)
          recent.value = [
            next.batch,
            ...recent.value.filter((b) => b.batch_id !== next.batch!.batch_id),
          ].slice(0, 3);
      } catch (e) {
        if (!disposed && readEpoch === epoch) {
          connected.value = false;
          connectionError.value = (e as Error).message;
        }
      } finally {
        loading.value = false;
        reading = null;
      }
    })();
    return reading;
  }
  function pollLoop() {
    clearTimeout(poll);
    if (disposed || suspended) return;
    poll = setTimeout(async () => {
      await refresh();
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
    busy.value = true;
    error.value = "";
    epoch++;
    // 刷新或响应丢失后保留不确定标识，不能通过页面重载绕过防重发。
    if (gateway.mode === "http")
      store(
        uncertainKey,
        JSON.stringify({
          action,
          batch_id: request.batch_id,
          sent_at: new Date().toISOString(),
        }),
      );
    try {
      const result = await gateway.control(request);
      if (disposed) return false;
      if (result.accepted) {
        pendingResult.value = { action, batch_id: result.batch_id };
        if (gateway.mode === "http")
          store(
            uncertainKey,
            JSON.stringify({
              accepted: true,
              action,
              batch_id: result.batch_id,
            }),
          );
      } else if (gateway.mode === "http") store(uncertainKey, null);
      await reading;
      await refresh();
      if (!result.accepted) {
        error.value = result.reason;
        return false;
      }
      void refreshRecent();
      return true;
    } catch (e) {
      if (disposed) return false;
      error.value = (e as Error).message;
      if (e instanceof GatewayError && e.uncertain) {
        uncertain.value = true;
        connected.value = false;
      }
      return false;
    } finally {
      busy.value = false;
    }
  }
  function suspend() {
    suspended = true;
    life++;
    clearTimeout(poll);
    clearTimeout(heartbeat);
    heartbeat = undefined;
    releaseLock?.();
    releaseLock = undefined;
    localControl.value = false;
    lockRequested = false;
  }
  function resume() {
    if (disposed) return;
    suspended = false;
    acquireLocalControl();
    void refresh();
    pollLoop();
  }
  onMounted(async () => {
    acquireLocalControl();
    await refresh();
    if (gateway.mode === "http" && localControl.value && gateway.claim) {
      try {
        await gateway.claim();
        await refresh();
      } catch (e) {
        error.value = (e as Error).message;
      }
    }
    if (disposed || suspended) return;
    void refreshRecent();
    pollLoop();
    heartbeatLoop();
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
    epoch++;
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
    refresh,
    refreshRecent,
    control,
  };
}
