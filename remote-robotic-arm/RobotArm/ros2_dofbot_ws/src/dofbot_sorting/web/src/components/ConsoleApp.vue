<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, watch } from "vue";
import { X } from "@lucide/vue";
import {
  COLORS,
  PHASE_LABELS,
  isActive,
  validColors,
  type Color,
  type ImageKind,
  motionLabel,
  type Scan,
} from "../domain";
import type { ConsoleGateway } from "../api/gateway";
import type { DemoGateway, DemoScenario } from "../demo/gateway";
import { useConsole } from "../composables/useConsole";
import { useViewContext, type Workspace } from "../composables/useViewContext";
import { useBatchRecord } from "../composables/useBatchRecord";
import WorkbenchShell from "./WorkbenchShell.vue";
import GlobalStatusBar from "./GlobalStatusBar.vue";
import SortingWorkspace from "./SortingWorkspace.vue";
import BatchPreparation from "./BatchPreparation.vue";
import { useVoiceInput } from "../composables/useVoiceInput";
import { parseVoiceIntent } from "../voice";
import InspectionWorkspace from "./InspectionWorkspace.vue";
import HistoryView from "./HistoryView.vue";
import BatchDetails from "./BatchDetails.vue";
import DeviceRecovery from "./DeviceRecovery.vue";
import DeviceReadiness from "./DeviceReadiness.vue";
import ReviewDialog from "./ReviewDialog.vue";
import ConsoleDialog from "./ConsoleDialog.vue";
import ImageViewer from "./ImageViewer.vue";

const props = defineProps<{
  gateway: ConsoleGateway;
  pollInterval: number;
  configurationError: string;
}>();
// This owner stays mounted for every workspace. Display selection never replaces active.
const {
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
} = useConsole(props.gateway, props.pollInterval);
const {
  view,
  context,
  update,
  navigate: navigateView,
  href,
  setQuery,
} = useViewContext();
const {
  record,
  loading: recordLoading,
  error: recordError,
  reload: reloadRecord,
} = useBatchRecord(
  props.gateway,
  computed(() => context.value.record),
);
const demo = props.gateway.mode === "demo";
const prepare = ref(false),
  selected = ref<Color[]>(COLORS.map((c) => c.id));
const preparing = computed(() => !active.value || (prepare.value && !isActive(active.value)));
const devicesOpen = ref(false),
  reviewOpen = ref(false);
const imageScan = shallowRef<Scan | null>(null),
  imageKind = ref<ImageKind>("annotated");
const scenario = ref<DemoScenario>("running"),
  demoRole = ref("controller");
const scrollPositions: Partial<Record<Workspace, number>> = {};
watch(view, (next, previous) => {
  scrollPositions[previous] = window.scrollY;
  void nextTick(() => window.scrollTo(0, scrollPositions[next] || 0));
});
let recordOrigin: HTMLElement | null = null,
  deviceOrigin: HTMLElement | null = null;
watch(
  () => active.value?.batch_id,
  () => {
    prepare.value = false;
  },
);
const roleLabel = computed(() =>
  loading.value
    ? "正在确认会话"
    : snapshot.value?.session.role === "controller" && localControl.value
      ? "控制页面"
      : "只读页面",
);
const claimable = computed(
  () => !demo && snapshot.value?.session.role === "reader",
);
const controlReason = computed(() =>
  uncertain.value
    ? "原控制请求结果待核对，请勿重复提交。"
    : pendingResult.value
      ? "请求已接受，等待服务端状态确认。"
      : busy.value
        ? "操作正在提交，请稍候。"
        : !connected.value
          ? "连接与设备状态待确认，当前不可控制。"
          : snapshot.value?.session.role !== "controller"
            ? "本页为只读页面，请显式申请控制权。"
            : !localControl.value
              ? "本页未取得控制锁，另一标签页可能正在控制。"
              : !canControl.value
                ? "控制会话已过期或待确认。"
                : "",
);
const phase = computed(() =>
  !connected.value
    ? "当前阶段待确认"
    : active.value?.state === "needs_review"
      ? "需现场核对执行结果"
      : active.value?.state === "stopping"
        ? "等待当前动作结束"
        : active.value?.state === "stopped"
          ? "流程已停止"
          : ["completed", "completed_with_skips"].includes(
                active.value?.state || "",
              )
            ? "流程结束"
            : `${active.value?.phase ? PHASE_LABELS[active.value.phase] : "阶段待确认"}${active.value?.action_detail ? ` · ${motionLabel(active.value.action_detail)}` : ""}`,
);
const message = computed(() =>
  [props.configurationError, connectionError.value, error.value]
    .filter(Boolean)
    .join(" "),
);
const voiceColorsReady = ref(false);
const voiceLocked = ref(false);
const voiceNote = ref("");
const voiceWarning = ref(false);
const starting = ref(false);
const stopAfterStart = ref(false);
const ownsControl = computed(
  () => localControl.value && snapshot.value?.session.role === "controller",
);

const voice = useVoiceInput(handleTranscript, () => {
  voiceColorsReady.value = false;
  voiceLocked.value = false;
  voiceNote.value = "";
  if (isActive(active.value) || starting.value || startDecision.value === undefined)
    voiceWarning.value = true;
});
const { enabled: voiceEnabled } = voice;
const voiceStatus = computed(() => voice.state.value === "listening"
  ? "正在监听"
  : voice.state.value === "loading"
    ? "正在加载语音识别…"
    : "已关闭");
const voiceMessage = computed(() => voice.unavailable || voice.error.value || voiceNote.value);

watch(ownsControl, (owned) => {
  if (!owned && voiceEnabled.value) deactivateVoice();
});
watch(() => active.value?.batch_id, () => {
  voiceColorsReady.value = false;
  voiceLocked.value = false;
  voiceNote.value = "";
});
watch([startDecision, active, canControl], () => {
  if (!stopAfterStart.value || startDecision.value === undefined) return;
  const batchId = startDecision.value;
  if (!batchId || (active.value?.batch_id === batchId && active.value.state !== "running")) {
    stopAfterStart.value = false;
    return;
  }
  if (active.value?.batch_id === batchId && canControl.value) {
    stopAfterStart.value = false;
    void control("stop");
  }
});

function deactivateVoice() {
  voice.stop();
  voiceColorsReady.value = false;
  voiceLocked.value = false;
  voiceNote.value = "";
}

function toggleVoice() {
  if (!preparing.value || view.value !== "run") return;
  if (voiceEnabled.value) deactivateVoice();
  else if (canControl.value) {
    voiceWarning.value = false;
    void voice.start();
  }
}

function stopCurrent() {
  if (starting.value || startDecision.value === undefined || pendingResult.value?.action === "start") {
    stopAfterStart.value = true;
    return;
  }
  void control("stop");
}

function handleTranscript(text: string) {
  if (!ownsControl.value) return;
  const intent = parseVoiceIntent(text);
  if (intent.type === "stop") {
    stopCurrent();
    return;
  }
  if (view.value !== "run" || isActive(active.value) || busy.value || uncertain.value || pendingResult.value)
    return;
  if (intent.type === "colors") {
    selected.value = intent.colors;
    voiceColorsReady.value = true;
    voiceLocked.value = true;
    voiceNote.value = "";
    if (!preparing.value) beginPrepare();
  } else if (intent.type === "invalid-colors") {
    voiceColorsReady.value = false;
    voiceNote.value = "报色失败，当前仍是原颜色列表。可重报，或点击「开始任务」使用当前列表。";
  } else if (intent.type === "start") {
    if (!preparing.value) beginPrepare();
    if (!voiceColorsReady.value) {
      if (!voiceNote.value) voiceNote.value = "请先报出本批要抓取的颜色。";
      return;
    }
    void start();
  }
}

function focusWorkspace() {
  void nextTick(() => document.getElementById("workspace-content")?.focus());
}
function navigate(next: Workspace) {
  navigateView(next);
  focusWorkspace();
}
function beginPrepare() {
  if (isActive(active.value)) {
    error.value = "当前批次尚未结束，请先结束当前批次。";
    return;
  }
  prepare.value = true;
  navigate("run");
}
async function start() {
  if (!preparing.value || !validColors(selected.value) || starting.value) return;
  starting.value = true;
  try {
    await control("start", selected.value);
  } finally {
    starting.value = false;
  }
}
function showRecord(id: string) {
  recordOrigin =
    document.activeElement instanceof HTMLElement
      ? document.activeElement
      : null;
  update({ view: "records", record: id });
  void nextTick(() =>
    document.querySelector<HTMLElement>(".batch-details")?.focus(),
  );
}
function closeRecord() {
  const closedId = context.value.record;
  update({ record: "" });
  if (!recordOrigin?.isConnected)
    recordOrigin = document.querySelector<HTMLElement>(
      `[data-record-id="${CSS.escape(closedId)}"]`,
    );
  void nextTick(() =>
    recordOrigin?.isConnected
      ? recordOrigin.focus({ preventScroll: true })
      : document
          .getElementById("workspace-content")
          ?.focus({ preventScroll: true }),
  );
}
function openDevices() {
  deviceOrigin = document.activeElement as HTMLElement;
  devicesOpen.value = true;
  void nextTick(() =>
    document.querySelector<HTMLElement>(".device-drawer")?.focus(),
  );
}
function closeDevices() {
  devicesOpen.value = false;
  void nextTick(
    () =>
      deviceOrigin?.isConnected && deviceOrigin.focus({ preventScroll: true }),
  );
}
function zoom(scan: Scan, kind: ImageKind) {
  imageScan.value = scan;
  imageKind.value = kind;
}
async function closeReview(batchId: string, note: string) {
  if (
    !canControl.value ||
    active.value?.batch_id !== batchId ||
    active.value.state !== "needs_review"
  ) {
    error.value = "批次或控制状态已变化，请重新核对。";
    return;
  }
  if (await control("close_review", [], note)) reviewOpen.value = false;
}
function inspectRecord() {
  update({ view: "inspect", inspectTab: "vision" });
  focusWorkspace();
}
async function changeScenario() {
  if (!demo) return;
  (props.gateway as DemoGateway).setScenario(scenario.value);
  prepare.value = false;
  navigateView("run");
  await refresh();
  await refreshRecent();
}
async function changeRole() {
  if (demo) {
    (props.gateway as DemoGateway).setRole(
      demoRole.value as "controller" | "reader",
    );
    await refresh();
  }
}
</script>
<template>
  <div class="app">
    <div v-if="demo" class="preview-bar">
      <span
        ><strong>交互演示</strong
        ><span class="preview-note">示例数据 · 不连接设备</span></span
      >
      <div class="preview-controls">
        <label
          >场景<select
            v-model="scenario"
            aria-label="切换演示场景"
            @change="changeScenario"
          >
            <option value="running">运行中</option>
            <option value="ready">准备启动</option>
            <option value="stopping">停止中</option>
            <option value="review">需人工确认</option>
            <option value="offline">连接中断</option>
            <option value="finished">包含跳过的结束</option>
            <option value="stopped">已停止</option>
          </select></label
        ><label
          >身份<select
            v-model="demoRole"
            aria-label="切换演示身份"
            @change="changeRole"
          >
            <option value="controller">控制页面</option>
            <option value="reader">只读页面</option>
          </select></label
        >
      </div>
    </div>
    <WorkbenchShell
      :view="view"
      :recent="recent"
      :loading="loading"
      :can-prepare="!isActive(active) && !busy && !uncertain && !pendingResult"
      :href="href"
      @navigate="navigate"
      @prepare="beginPrepare"
      @record="showRecord"
    >
      <template #status
        ><GlobalStatusBar
          :batch="active"
          :connected="connected"
          :loading="loading"
          :can-control="canControl"
          :role-label="roleLabel"
          :busy="busy"
          :uncertain="uncertain"
          :message="message"
          :voice-disconnected="voiceWarning"
          :pending-result="pendingResult"
          :claimable="claimable"
          :configured="gateway.mode !== 'unconfigured'"
          @claim="claim"
          @release="release"
          @refresh="refresh"
          @stop="stopCurrent"
          @dismiss-voice-warning="voiceWarning = false"
          @review="reviewOpen = true"
          @current="navigate('run')"
        >
          <button v-if="gateway.mode === 'http' && gateway.deviceControl" class="text-button" @click="openDevices">设备与恢复</button>
        </GlobalStatusBar></template>
      <template v-if="view === 'run'">
        <section v-if="preparing" class="sorting-workspace preparation-workspace" aria-label="批次准备">
          <div class="page-head"><h1>分拣作业</h1></div>
          <BatchPreparation
            v-model:colors="selected"
            :readiness="snapshot?.readiness || null"
            :connected="connected"
            :can-control="canControl"
            :claimable="claimable && !uncertain"
            :busy="busy"
            :control-reason="controlReason"
            :role-label="roleLabel"
            :voice-enabled="voiceEnabled"
            :voice-status="voiceStatus"
            :voice-unavailable="!!voice.unavailable"
            :voice-message="voiceMessage"
            :voice-locked="voiceLocked || uncertain || !!pendingResult"
            @start="start"
            @claim="claim"
            @toggle-voice="toggleVoice"
          />
        </section>
        <SortingWorkspace
          v-else-if="active"
          :key="active.batch_id"
          :gateway="gateway"
          :batch="active"
          :readiness="snapshot?.readiness || null"
          :connected="connected"
          :can-control="canControl"
          :busy="busy"
          :control-reason="controlReason"
          :phase="phase"
          :demo="demo"
          @stop="stopCurrent"
          @review="reviewOpen = true"
          @prepare="beginPrepare"
          @devices="openDevices"
          @inspect="
            update({ view: 'inspect', inspectTab: 'vision', record: '' });
            focusWorkspace();
          "
          @record="showRecord"
          @zoom="zoom"
        />
      </template>
      <InspectionWorkspace
        v-else-if="view === 'inspect'"
        :batch="context.record ? record : active"
        :readiness="snapshot?.readiness || null"
        :connected="connected"
        :demo="demo"
        :tab="context.inspectTab"
        :historical="!!context.record"
        :loading="!!context.record && recordLoading"
        :error="recordError"
        @tab="update({ inspectTab: $event })"
        @current="navigate('run')"
        @zoom="zoom"
      />
      <div
        v-else
        class="records-layout"
        :class="{ 'has-detail': !!context.record }"
      >
        <HistoryView
          :gateway="gateway"
          :query="context.query"
          @query="setQuery"
          @record="showRecord"
        /><BatchDetails
          v-if="context.record"
          :id="context.record"
          :batch="record"
          :loading="recordLoading"
          :error="recordError"
          :demo="demo"
          @close="closeRecord"
          @retry="reloadRecord"
          @inspect="inspectRecord"
          @zoom="zoom"
        />
      </div>
    </WorkbenchShell>
    <aside
      v-if="devicesOpen"
      class="device-drawer"
      role="region"
      aria-label="设备就绪检查"
      tabindex="-1"
      @keydown.esc="closeDevices"
    >
      <div class="section-heading">
        <h2>设备就绪检查</h2>
        <button
          class="icon-button"
          aria-label="关闭设备详情"
          @click="closeDevices"
        >
          <X :size="18" />
        </button>
      </div>
      <DeviceRecovery v-if="gateway.mode === 'http' && gateway.deviceControl && gateway.deviceStatus"
        :gateway="gateway" :enabled="canControl && !isActive(active)" :active="isActive(active)" />
      <DeviceReadiness
        :readiness="snapshot?.readiness || null"
        :connected="connected"
        :colors="preparing ? selected : active?.expected_colors || []"
      /><button
        class="button"
        @click="
          closeDevices();
          navigate('inspect');
        "
      >
        进入设备检查
      </button>
    </aside>
    <ReviewDialog
      :open="reviewOpen"
      :batch="active"
      :can-control="canControl"
      :busy="busy"
      :error="error"
      @close="reviewOpen = false"
      @submit="closeReview"
    />
    <ConsoleDialog
      :open="!!imageScan"
      :title="`${imageKind === 'annotated' ? '标注图' : '原图'} · ${imageScan?.scan_id || ''}`"
      wide
      @close="imageScan = null"
      ><ImageViewer
        v-if="imageScan"
        :key="`${imageScan.scan_id}-${imageKind}`"
        :scan="imageScan"
        :initial-kind="imageKind"
        phase=""
        :stale="false"
        :demo="demo"
        expanded
    /></ConsoleDialog>
  </div>
</template>
