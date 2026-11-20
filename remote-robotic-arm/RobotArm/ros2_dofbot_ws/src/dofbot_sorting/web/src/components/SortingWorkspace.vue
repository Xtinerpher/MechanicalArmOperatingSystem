<script setup lang="ts">
import { nextTick, ref, useId, watch } from "vue";
import {
  type Batch,
  type Color,
  type Readiness,
  type Scan,
  type ImageKind,
  type Phase,
} from "../domain";
import DetectionCandidates from "./DetectionCandidates.vue";
import BatchPreparation from "./BatchPreparation.vue";
import TaskControlPanel from "./TaskControlPanel.vue";
import DeviceReadiness from "./DeviceReadiness.vue";
import ImageViewer from "./ImageViewer.vue";
import BatchProgress from "./BatchProgress.vue";
import PhaseInspector from "./PhaseInspector.vue";
import StatusBadge from "./StatusBadge.vue";
import TargetList from "./TargetList.vue";
import ResultTable from "./ResultTable.vue";
import EventTimeline from "./EventTimeline.vue";
const props = defineProps<{
  batch: Batch | null;
  readiness: Readiness | null;
  preparing: boolean;
  connected: boolean;
  canControl: boolean;
  claimable: boolean;
  busy: boolean;
  controlReason: string;
  roleLabel: string;
  phase: string;
  demo: boolean;
}>();
const colors = defineModel<Color[]>("colors", { required: true });
defineEmits<{
  start: [];
  claim: [];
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
        <p class="page-description">
          {{
            preparing
              ? "确认预期目标与设备状态，开始本次分拣。"
              : "观察当前批次，跟踪目标与执行反馈。"
          }}
        </p>
      </div>
      <StatusBadge v-if="batch && !preparing" :state="batch.state" />
    </div>
    <div v-if="batch && !preparing" class="batch-context">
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
    <div
      class="operation-grid"
      :class="{ 'aux-collapsed': !panel && !preparing }"
    >
      <div class="observation-column">
        <ImageViewer
          :key="preparing ? 'preparation' : batch?.batch_id"
          :scan="preparing ? null : batch?.latest_scan || null"
          :phase="preparing ? '启动后等待本批首次扫描' : phase"
          :stale="!connected"
          :panel="panel"
          :demo="demo"
          :show-panel-toggle="!preparing"
          @toggle-panel="panel = !panel"
          @zoom="(s, k) => $emit('zoom', s, k)"
        />
        <details v-if="batch && !preparing" class="candidate-disclosure">
          <summary>
            扫描候选 {{ batch.latest_scan?.detections.length ?? "—" }} 个
          </summary>
          <DetectionCandidates :scan="batch.latest_scan" />
        </details>
        <div v-if="batch && !preparing" class="scan-entry">
          <span class="caption">候选只用于查看识别证据</span
          ><button class="inline-link" @click="$emit('inspect')">
            进入视觉检查
          </button>
        </div>
      </div>
      <BatchPreparation
        v-if="preparing"
        v-model:colors="colors"
        :readiness="readiness"
        :connected="connected"
        :can-control="canControl"
        :claimable="claimable"
        :busy="busy"
        :control-reason="controlReason"
        :role-label="roleLabel"
        @start="$emit('start')"
        @claim="$emit('claim')"
      />
      <aside v-else-if="batch" class="task-column" aria-label="当前任务与控制">
        <section v-if="panel" class="target-panel">
          <div class="section-heading">
            <h2>预期目标</h2>
            <span class="caption">{{ batch.expected_colors.length }} 件</span>
          </div>
          <TargetList
            :targets="batch.targets"
            selectable
            :selected-id="targetId"
            @select="targetId = $event"
          /><ResultTable :targets="batch.targets" compact />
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
      v-if="batch && !preparing"
      :batch="batch"
      :target-id="targetId"
      @clear="targetId = ''"
    />
  </section>
</template>
