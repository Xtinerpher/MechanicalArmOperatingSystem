<script setup lang="ts">
import { defineAsyncComponent, nextTick, ref, useId, watch } from "vue";
import { PanelRightClose, PanelRightOpen } from "@lucide/vue";
import type { ConsoleGateway } from "../api/gateway";
import CameraPreview from "./CameraPreview.vue";
import {
  type Batch,
  type Readiness,
  type Scan,
  type ImageKind,
  type Phase,
} from "../domain";
import DetectionCandidates from "./DetectionCandidates.vue";
import TaskControlPanel from "./TaskControlPanel.vue";
import DeviceReadiness from "./DeviceReadiness.vue";
import ImageViewer from "./ImageViewer.vue";
import BatchProgress from "./BatchProgress.vue";
import PhaseInspector from "./PhaseInspector.vue";
import StatusBadge from "./StatusBadge.vue";
import GraspReport from "./GraspReport.vue";
import TargetList from "./TargetList.vue";
import ResultTable from "./ResultTable.vue";
import EventTimeline from "./EventTimeline.vue";
const ArmView = defineAsyncComponent(() => import("./ArmView.vue"));
const views = [
  { id: "image", label: "识别画面" },
  { id: "camera", label: "实时相机" },
  { id: "arm", label: "机械臂三维" },
] as const;
const view = ref<(typeof views)[number]["id"]>("image");

const props = defineProps<{
  gateway: ConsoleGateway;
  batch: Batch;
  readiness: Readiness | null;
  connected: boolean;
  canControl: boolean;
  busy: boolean;
  controlReason: string;
  phase: string;
  demo: boolean;
}>();
defineEmits<{
  stop: [];
  review: [];
  prepare: [];
  devices: [];
  inspect: [];
  record: [id: string];
  zoom: [scan: Scan, kind: ImageKind];
}>();
const panel = ref(true),
  targetId = ref("");
const selectedPhase = ref<Phase | null>(null);
const phaseInspectorId = useId();
function inspectPhase(phase: Phase) {
  selectedPhase.value = selectedPhase.value === phase ? null : phase;
}
function closePhase() {
  const phase = selectedPhase.value;
  selectedPhase.value = null;
  void nextTick(
    () =>
      phase &&
      document
        .getElementById(`${phaseInspectorId}-${phase}`)
        ?.focus({ preventScroll: true }),
  );
}
watch(
  () => props.batch?.batch_id,
  () => {
    targetId.value = "";
    selectedPhase.value = null;
  },
);
</script>
<template>
  <section class="sorting-workspace" aria-label="分拣作业">
    <div class="page-head">
      <div>
        <h1>分拣作业</h1>
      </div>
      <StatusBadge :state="batch.state" />
    </div>
    <div class="batch-context">
      <div class="batch-line">
        <strong class="mono">{{ batch.batch_id }}</strong><button
          class="inline-link"
          @click="$emit('devices')"
        >
          设备详情
        </button>
      </div>
      <BatchProgress
        :batch="batch"
        :stale="!connected"
        :selected-phase="selectedPhase"
        :inspection-id="phaseInspectorId"
        @inspect="inspectPhase"
      />
      <PhaseInspector
        v-if="selectedPhase"
        :id="phaseInspectorId"
        :phase="selectedPhase"
        :batch="batch"
        :stale="!connected"
        @close="closePhase"
        @inspect-vision="$emit('inspect')"
      />
    </div>
    <GraspReport :batch="batch" :stale="!connected" />
    <div
      class="operation-grid"
      :class="{ 'aux-collapsed': !panel }"
    >
      <div class="observation-column">
        <section class="visual workbench-visual" aria-label="主展示区">
          <div class="visual-heading">
            <div class="view-tabs" aria-label="主展示内容">
              <button v-for="option in views" :key="option.id" type="button"
                :aria-pressed="view === option.id" @click="view = option.id">
                {{ option.label }}
              </button>
            </div>
            <button type="button" class="icon-button"
              :aria-label="panel ? '收起辅助信息' : '展开辅助信息'" :aria-expanded="panel"
              @click="panel = !panel">
              <PanelRightClose v-if="panel" :size="17" /><PanelRightOpen v-else :size="17" />
            </button>
          </div>
          <ImageViewer v-show="view === 'image'"
            :scan="batch.latest_scan"
            :phase="phase"
            :stale="!connected"
            :demo="demo"
            @zoom="(s, k) => $emit('zoom', s, k)"
          />
          <CameraPreview v-if="view === 'camera'" :gateway="gateway"
            :sample="demo ? batch?.latest_scan ?? null : null" />
          <ArmView v-else-if="view === 'arm'" :gateway="gateway" :batch="batch"
            :connected="connected" />
        </section>
        <details class="candidate-disclosure">
          <summary>
            扫描候选 {{ batch.latest_scan?.detections.length ?? "—" }} 个
          </summary>
          <DetectionCandidates :scan="batch.latest_scan" />
        </details>
        <div class="scan-entry">
          <button class="inline-link" @click="$emit('inspect')">
            进入视觉检查
          </button>
        </div>
      </div>
      <aside class="task-column" aria-label="当前任务与控制">
        <section v-if="panel" class="target-panel">
          <div class="section-heading">
            <h2>预期目标</h2>
            <span class="caption">{{ batch.expected_colors.length }} 件</span>
          </div>
          <TargetList
            :targets="batch.targets"
            :attempts="batch.attempts"
            selectable
            :selected-id="targetId"
            @select="targetId = $event"
          /><ResultTable :targets="batch.targets" :verified="!!batch.attempts" compact />
        </section>
        <TaskControlPanel
          :batch="batch"
          :can-control="canControl"
          :busy="busy"
          :control-reason="controlReason"
          @stop="$emit('stop')"
          @review="$emit('review')"
          @prepare="$emit('prepare')"
          @record="$emit('record', batch.batch_id)"
        />
        <details v-if="panel" class="device-disclosure">
          <summary>设备就绪与预期目标</summary>
          <DeviceReadiness
            :readiness="readiness"
            :connected="connected"
            :colors="batch.expected_colors"
            compact
          />
        </details>
      </aside>
    </div>
    <EventTimeline
      :batch="batch"
      :target-id="targetId"
      @clear="targetId = ''"
    />
  </section>
</template>
