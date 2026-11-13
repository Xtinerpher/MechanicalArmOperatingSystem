<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  ref,
  shallowRef,
  watch,
} from "vue";
import {
  Boxes,
  Plus,
  ScanLine,
  History,
  ChevronDown,
  ArrowRight,
  Square,
  RefreshCw,
} from "@lucide/vue";
import {
  BATCH_LABELS,
  COLORS,
  PHASE_LABELS,
  colorInfo,
  formatTime,
  hasAnomaly,
  isActive,
  validColors,
  type Batch,
  type Color,
  type ImageKind,
  type Scan,
} from "../domain";
import type { ConsoleGateway } from "../api/gateway";
import type { DemoGateway, DemoScenario } from "../demo/gateway";
import { useConsole } from "../composables/useConsole";
import { useViewportScale } from "../composables/useViewportScale";
import StatusBadge from "./StatusBadge.vue";
import ResultTable from "./ResultTable.vue";
import TargetList from "./TargetList.vue";
import ImageViewer from "./ImageViewer.vue";
import BatchAssistant from "./BatchAssistant.vue";
import BatchProgress from "./BatchProgress.vue";
import HistoryView from "./HistoryView.vue";
import ConsoleDialog from "./ConsoleDialog.vue";
import SceneView from "./SceneView.vue";

const props = defineProps<{
  gateway: ConsoleGateway;
  pollInterval: number;
  configurationError: string;
}>();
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
  refresh,
  refreshRecent,
  control,
  claim,
  release,
} = useConsole(props.gateway, props.pollInterval);
const demo = props.gateway.mode === "demo";
const { scale, layoutHeight } = useViewportScale();
const page = ref<"monitor" | "history">("monitor"),
  prepare = ref(false),
  panel = ref(true),
  selected = ref<Color[]>(COLORS.map((c) => c.id));
watch(
  () => active.value?.batch_id,
  () => {
    prepare.value = false;
  },
);
const dialogType = ref<"devices" | "record" | "review" | "image" | null>(null),
  dialogTitle = ref("");
const record = shallowRef<Batch | null>(null),
  dialogError = ref(""),
  dialogLoading = ref(false);
const imageScan = shallowRef<Scan | null>(null),
  imageKind = ref<ImageKind>("annotated");
const inspected = ref(false),
  reviewNote = ref(""),
  scenario = ref<DemoScenario>("running"),
  demoRole = ref("controller");
const mainHeading = ref<HTMLElement | null>(null);
let recordRequest = 0;
const preparing = computed(() => prepare.value || !active.value);
const effectiveColors = computed(() =>
  preparing.value ? selected.value : active.value?.expected_colors || [],
);
const roleLabel = computed(() =>
  loading.value
    ? "正在确认会话"
    : snapshot.value?.session.role === "controller" && localControl.value
      ? "控制页面"
      : "只读页面",
);
const deviceReady = computed(
  () => connected.value && snapshot.value?.readiness.ready,
);
const deviceLabel = computed(() =>
  !connected.value
    ? "设备状态待确认"
    : deviceReady.value
      ? "设备已就绪"
      : "设备尚未就绪",
);
const phase = computed(() =>
  !connected.value
    ? "当前阶段待确认"
    : active.value?.state === "needs_review"
      ? "执行结果未知"
      : active.value?.state === "stopping"
        ? "等待当前动作结束"
        : active.value?.state === "stopped"
          ? "流程已停止"
          : active.value?.state === "completed" ||
              active.value?.state === "completed_with_skips"
            ? "流程结束"
            : `${active.value?.phase ? PHASE_LABELS[active.value.phase] : "运行"}${active.value?.action_detail ? ` · ${active.value.action_detail}` : ""}`,
);
const message = computed(
  () => props.configurationError || connectionError.value || error.value,
);
const deviceNames = {
  camera: "相机",
  inference: "推理服务",
  arm: "机械臂",
  calibration: "标定",
  storage: "存储",
};
function openDialog(type: NonNullable<typeof dialogType.value>, title: string) {
  dialogError.value = "";
  dialogTitle.value = title;
  dialogType.value = type;
}
function closeDialog() {
  recordRequest++;
  dialogType.value = null;
}
function navigate(next: "monitor" | "history") {
  page.value = next;
  void nextTick(() => mainHeading.value?.focus());
}
function beginPrepare() {
  if (!canControl.value) return;
  if (isActive(active.value)) {
    error.value = "当前批次尚未结束，请先结束当前批次。";
    return;
  }
  prepare.value = true;
  navigate("monitor");
}
async function start() {
  if (!validColors(selected.value)) return;
  if (await control("start", selected.value)) {
    prepare.value = false;
  }
}
async function showRecord(id: string) {
  record.value = null;
  openDialog("record", id);
  dialogLoading.value = true;
  const request = ++recordRequest;
  try {
    const batch = await props.gateway.batch(id);
    if (request === recordRequest) {
      record.value = batch;
      dialogTitle.value = id;
    }
  } catch (e) {
    if (request === recordRequest) dialogError.value = (e as Error).message;
  } finally {
    if (request === recordRequest) dialogLoading.value = false;
  }
}
function zoom(scan: Scan, kind: ImageKind) {
  imageScan.value = scan;
  imageKind.value = kind;
  openDialog(
    "image",
    `${kind === "annotated" ? "标注图" : "原图"} · ${scan.scan_id}`,
  );
}
function openReview() {
  inspected.value = false;
  reviewNote.value = "";
  openDialog("review", "现场检查后关闭批次");
}
async function closeReview() {
  if (!inspected.value) return;
  if (!reviewNote.value.trim()) {
    dialogError.value = "处理说明不能为空。";
    return;
  }
  if (await control("close_review", [], reviewNote.value)) closeDialog();
}
async function changeScenario() {
  if (!demo) return;
  (props.gateway as DemoGateway).setScenario(scenario.value);
  prepare.value = false;
  page.value = "monitor";
  if (scenario.value === "offline") await refresh();
  else {
    await refresh();
    await refreshRecent();
  }
}
async function changeRole() {
  if (demo) {
    (props.gateway as DemoGateway).setRole(
      demoRole.value as "controller" | "reader",
    );
    await refresh();
  }
}
onBeforeUnmount(() => recordRequest++);
</script>

<template>
  <div
    class="app"
    :style="{ zoom: scale, '--layout-height': `${layoutHeight}px` }"
  >
    <div v-if="demo" class="preview-bar">
      <span
        ><strong>交互演示</strong
        ><span class="preview-note">示例数据</span></span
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
    <div class="shell">
      <aside class="sidebar" aria-label="主导航">
        <div class="brand"><Boxes :size="21" /><span>分拣工作台</span></div>
        <button
          type="button"
          class="new-button"
          :disabled="!canControl"
          @click="beginPrepare"
        >
          <Plus :size="16" />新建批次
        </button>
        <nav class="nav">
          <button
            type="button"
            class="nav-button"
            :class="{ selected: page === 'monitor' }"
            :aria-current="page === 'monitor' ? 'page' : undefined"
            @click="navigate('monitor')"
          >
            <ScanLine :size="17" />运行监控</button
          ><button
            type="button"
            class="nav-button"
            :class="{ selected: page === 'history' }"
            :aria-current="page === 'history' ? 'page' : undefined"
            @click="navigate('history')"
          >
            <History :size="17" />历史记录
          </button>
        </nav>
        <div class="recent-list">
          <div class="recent-title">最近批次</div>
          <button
            v-for="batch in recent"
            :key="batch.batch_id"
            type="button"
            class="recent"
            @click="showRecord(batch.batch_id)"
          >
            <span class="recent-id">{{ batch.batch_id }}</span
            ><StatusBadge :state="batch.state" :anomaly="hasAnomaly(batch)" />
          </button>
          <p v-if="!recent.length" class="caption">
            {{ loading ? "正在查询…" : "尚无可用记录" }}
          </p>
        </div>
      </aside>
      <main class="main" ref="mainHeading" tabindex="-1">
        <header class="topline">
          <div class="breadcrumb">
            工作台<span>/</span
            ><span>{{ page === "monitor" ? "运行监控" : "历史记录" }}</span>
          </div>
          <div class="session">
            {{ roleLabel }}
            <button
              v-if="!demo && snapshot?.session.role === 'reader'"
              class="text-button"
              type="button"
              :disabled="!connected || busy || uncertain"
              @click="claim"
            >
              申请控制权
            </button>
            <button
              v-if="!demo && canControl && !isActive(active)"
              class="text-button"
              type="button"
              @click="release"
            >
              释放控制权
            </button>
          </div>
        </header>
        <section v-if="page === 'monitor'" aria-label="运行监控">
          <div class="page-head">
            <div class="title-group">
              <h1>{{ preparing ? "准备批次" : "运行监控" }}</h1>
              <StatusBadge v-if="active && !preparing" :state="active.state" />
            </div>
            <div>
              <button
                v-if="active?.state === 'running' && !preparing"
                class="button danger-action"
                type="button"
                :disabled="!canControl"
                @click="control('stop')"
              >
                <Square :size="15" />{{
                  busy ? "正在提交…" : "停止批次"
                }}</button
              ><button
                v-else-if="active?.state === 'stopping'"
                type="button"
                class="button"
                disabled
              >
                正在停止…</button
              ><button
                v-else-if="active && !isActive(active) && !preparing"
                type="button"
                class="button"
                :disabled="!canControl"
                @click="beginPrepare"
              >
                <Plus :size="16" />新建批次
              </button>
            </div>
          </div>
          <div class="readiness">
            <button
              type="button"
              class="text-button"
              @click="openDialog('devices', '设备就绪检查')"
            >
              <span
                class="dot"
                :class="deviceReady ? 'success' : 'warning'"
              ></span
              >{{ deviceLabel }}<ChevronDown :size="15" />
            </button>
          </div>
          <div v-if="message || uncertain" class="notice" role="status">
            <div>
              <strong>{{
                uncertain
                  ? "控制结果待核对"
                  : !connected
                    ? "连接不可用"
                    : "操作未完成"
              }}</strong
              >{{
                message || "请通过现场及服务端记录核对该次操作，勿重复提交。"
              }}
            </div>
            <button
              v-if="gateway.mode !== 'unconfigured'"
              type="button"
              class="button"
              :disabled="loading"
              @click="refresh"
            >
              <RefreshCw :size="15" />重新查询
            </button>
          </div>
          <div v-if="pendingResult" class="notice" role="status">
            <div>
              <strong>请求已接受</strong>等待批次
              {{ pendingResult.batch_id }} 的服务端状态。
            </div>
          </div>
          <div
            v-if="active?.state === 'needs_review'"
            class="notice danger"
            role="status"
          >
            <div>
              <strong>需现场核对</strong
              >{{ active.reason || "设备或执行结果尚未确认。" }}
            </div>
            <button
              type="button"
              class="button"
              :disabled="!canControl"
              @click="openReview"
            >
              检查后关闭批次
            </button>
          </div>
          <div v-if="active?.state === 'stopping'" class="notice" role="status">
            <div><strong>正在停止</strong>等待当前动作结束，已禁止新目标。</div>
          </div>
          <div v-if="preparing" class="ready">
            <form @submit.prevent="start">
              <fieldset>
                <legend>
                  预期颜色
                  <span class="caption"
                    >每色一块 · 已选 {{ selected.length }} 种</span
                  >
                </legend>
                <div class="color-options">
                  <label
                    v-for="color in COLORS"
                    :key="color.id"
                    class="color-option"
                    ><input
                      v-model="selected"
                      :value="color.id"
                      type="checkbox"
                      name="expected_colors"
                    /><span class="swatch" :data-color="color.id"></span
                    ><span
                      >{{ color.name }}<small>{{ color.category }}</small></span
                    ></label
                  >
                </div>
              </fieldset>
              <section class="placement">
                <h3>摆放要求</h3>
                <ul v-if="snapshot?.readiness.placement_instructions.length">
                  <li
                    v-for="line in snapshot.readiness.placement_instructions"
                    :key="line"
                  >
                    {{ line }}
                  </li>
                </ul>
                <p v-else class="caption">尚未取得现场工作区与允许朝向说明。</p>
              </section>
              <div class="form-footer">
                <span v-if="!selected.length" class="error" role="alert"
                  >请至少选择一种颜色。</span
                ><button
                  class="button primary"
                  type="submit"
                  :disabled="
                    !canControl ||
                    !deviceReady ||
                    !validColors(selected) ||
                    isActive(active)
                  "
                >
                  {{ busy ? "正在提交…" : "启动批次" }}<ArrowRight :size="16" />
                </button>
              </div>
            </form>
          </div>
          <template v-else-if="active"
            ><div class="batch-line">
              <strong aria-label="当前批次编号">{{ active.batch_id }}</strong>
            </div>
            <BatchProgress
              :key="active.batch_id"
              :batch="active"
              :stale="!connected" />
            <div class="workspace" :class="{ 'panel-hidden': !panel }">
              <ImageViewer
                :key="active.batch_id"
                :scan="active.latest_scan"
                :phase="phase"
                :stale="!connected"
                :panel="panel"
                :demo="demo"
                @toggle-panel="panel = !panel"
                @zoom="zoom"
              /><BatchAssistant
                v-if="panel"
                :batch="active"
                @record="showRecord"
              /></div
          ></template>
        </section>
        <HistoryView v-else :gateway="gateway" @record="showRecord" />
      </main>
    </div>
    <ConsoleDialog
      :open="dialogType !== null"
      :title="dialogTitle"
      :wide="dialogType === 'image'"
      @close="closeDialog"
    >
      <p v-if="dialogLoading" role="status" class="caption">
        正在查询批次详情…
      </p>
      <p v-if="dialogError" class="error" role="alert">{{ dialogError }}</p>
      <template v-if="dialogType === 'devices'"
        ><dl class="version-list">
          <dt>{{ preparing ? "准备选择" : "当前批次" }}</dt>
          <dd>{{ preparing ? "尚未启动" : active?.batch_id }}</dd>
          <dt>预期数量</dt>
          <dd>{{ effectiveColors.length }} 件</dd>
          <dt>预期颜色</dt>
          <dd>
            {{
              effectiveColors.map((c) => colorInfo(c).name).join("、") ||
              "尚未选择"
            }}
          </dd>
          <dt>最近确认</dt>
          <dd>
            {{ !connected && snapshot ? "连接中断前 · " : ""
            }}{{ formatTime(snapshot?.readiness.checked_at, true) }}
          </dd>
        </dl>
        <div
          v-for="id in Object.keys(deviceNames) as (keyof typeof deviceNames)[]"
          :key="id"
          class="device-row"
        >
          <span>{{ deviceNames[id] }}</span
          ><span
            class="status-badge"
            :data-tone="
              connected &&
              snapshot?.readiness.devices.find((d) => d.id === id)?.ready
                ? 'success'
                : 'warning'
            "
            >{{
              connected &&
              snapshot?.readiness.devices.find((d) => d.id === id)?.ready
                ? "已就绪"
                : "待确认"
            }}</span
          ><span
            v-if="snapshot?.readiness.devices.find((d) => d.id === id)?.reason"
            class="caption"
            >{{
              snapshot.readiness.devices.find((d) => d.id === id)?.reason
            }}</span
          >
        </div></template
      >
      <template v-if="dialogType === 'record' && record"
        ><div class="dialog-summary">
          <StatusBadge
            :state="record.state"
            :anomaly="hasAnomaly(record)"
          /><time :datetime="record.started_at" aria-label="批次开始时间">{{
            formatTime(record.started_at, true)
          }}</time>
        </div>
        <ResultTable :targets="record.targets" />
        <div class="block-head"><strong>目标结果</strong></div>
        <TargetList :targets="record.targets" />
        <details v-if="hasAnomaly(record)" class="target">
          <summary>异常详情</summary>
          <div class="target-details">
            <p>
              {{
                record.review_note || record.reason || "具体原因见目标详情。"
              }}
            </p>
          </div>
        </details>
        <details class="secondary-info">
          <summary>关联记录</summary>
          <dl class="version-list">
            <dt>最近扫描</dt>
            <dd>
              <code>{{ record.latest_scan?.scan_id || "暂无扫描记录" }}</code>
            </dd>
            <dt>模型版本</dt>
            <dd>{{ record.latest_scan?.model_version || "尚无记录" }}</dd>
            <dt>标定版本</dt>
            <dd>{{ record.latest_scan?.calibration_version || "尚无记录" }}</dd>
          </dl>
          <div
            v-for="event in record.events"
            :key="event.event_id"
            class="target-details"
          >
            <p>
              事件 <code>{{ event.event_id }}</code>
            </p>
            <p v-if="event.command_id">
              动作 <code>{{ event.command_id }}</code>
            </p>
            <p v-if="event.scan_id">
              扫描 <code>{{ event.scan_id }}</code>
            </p>
            <p>{{ event.reason }}</p>
          </div>
        </details>
        <div v-if="record.latest_scan" class="record-image">
          <ImageViewer
            :key="record.batch_id"
            :scan="record.latest_scan"
            phase="历史扫描"
            :stale="false"
            :panel="false"
            :demo="demo"
            historical
            @zoom="zoom"
          /></div
      ></template>
      <form
        v-if="dialogType === 'review'"
        class="review-form"
        @submit.prevent="closeReview"
      >
        <p class="caption">关闭 {{ active?.batch_id }} 后保留原异常结果。</p>
        <label
          ><input
            v-model="inspected"
            type="checkbox"
            required
          />已在现场检查并处理</label
        ><label for="review-note"
          >处理说明 <span class="caption">必填</span></label
        ><textarea
          id="review-note"
          v-model="reviewNote"
          required
          placeholder="记录检查结果与已采取的处理"
        ></textarea>
        <div class="dialog-actions">
          <button type="button" class="button" @click="closeDialog">取消</button
          ><button type="submit" class="button primary" :disabled="!canControl">
            确认关闭批次
          </button>
        </div>
      </form>
      <ImageViewer
        v-if="dialogType === 'image' && imageScan"
        :key="`${imageScan.scan_id}-${imageKind}`"
        :scan="imageScan"
        :initial-kind="imageKind"
        phase=""
        :stale="false"
        :panel="false"
        :demo="demo"
        expanded
      />
    </ConsoleDialog>
  </div>
</template>
