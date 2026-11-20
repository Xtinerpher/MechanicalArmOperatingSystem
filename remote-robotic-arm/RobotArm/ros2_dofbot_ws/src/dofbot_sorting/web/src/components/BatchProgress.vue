<script setup lang="ts">
import { computed } from "vue";
import { countResults, PHASE_LABELS, type Batch, type Phase } from "../domain";

const props = defineProps<{
  batch: Batch;
  stale: boolean;
  selectedPhase?: Phase | null;
  inspectionId?: string;
}>();
defineEmits<{ inspect: [phase: Phase] }>();
const counts = computed(() => countResults(props.batch.targets));
// 未知结果仍待核对，不能通过关闭批次或经过时间推进进度。
const ended = computed(
  () => counts.value.completed + counts.value.failed + counts.value.skipped,
);
const total = computed(() => props.batch.targets.length);
const fraction = computed(() => (total.value ? ended.value / total.value : 0));
const phases: Phase[] = ["observing", "recognizing", "locating", "executing"];
const phaseIndex = computed(() =>
  ["running", "stopping"].includes(props.batch.state) && props.batch.phase
    ? phases.indexOf(props.batch.phase)
    : -1,
);
const animating = computed(
  () =>
    !props.stale && props.batch.state === "running" && phaseIndex.value >= 0,
);
const description = computed(
  () =>
    `${props.stale ? "此前进度，" : ""}已结束 ${ended.value} 个，共 ${total.value} 个${counts.value.unknown ? `，${counts.value.unknown} 个待核对` : ""}`,
);
</script>

<template>
  <div class="batch-progress" :class="{ stale, 'is-animating': animating }">
    <div
      class="progress-track"
      role="progressbar"
      aria-label="目标处理进度"
      :aria-valuemin="0"
      :aria-valuemax="total"
      :aria-valuenow="ended"
      :aria-valuetext="description"
    >
      <div
        class="progress-fill"
        :style="{ transform: `scaleX(${fraction})` }"
      ></div>
    </div>
    <div class="phase-steps">
      <div
        v-if="phaseIndex >= 0"
        class="phase-highlight"
        :style="{ transform: `translateX(${phaseIndex * 100}%)` }"
        aria-hidden="true"
      ></div>
      <ol aria-label="流程阶段，点击查看说明与记录">
        <li
          v-for="(phase, index) in phases"
          :key="phase"
          :aria-current="index === phaseIndex ? 'step' : undefined"
          :class="{ current: index === phaseIndex }"
        >
          <button
            type="button"
            class="phase-step-button"
            :id="inspectionId ? `${inspectionId}-${phase}` : undefined"
            :data-phase="phase"
            :aria-pressed="selectedPhase === phase"
            :aria-expanded="selectedPhase === phase"
            :aria-controls="inspectionId"
            :aria-label="`${PHASE_LABELS[phase]}：查看阶段说明与记录`"
            @click="$emit('inspect', phase)"
          >
            <span
              class="phase-indicator"
              :class="{ waiting: index === phaseIndex && animating }"
              aria-hidden="true"
            ></span>
            {{ PHASE_LABELS[phase] }}
          </button>
        </li>
      </ol>
    </div>
    <span
      v-if="!stale && batch.state === 'running' && phaseIndex < 0"
      class="caption"
      >阶段待确认</span
    >
  </div>
</template>
