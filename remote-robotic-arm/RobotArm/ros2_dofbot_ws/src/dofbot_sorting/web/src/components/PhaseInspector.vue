<script setup lang="ts">
import { X } from "@lucide/vue";
import { PHASE_LABELS, type Batch, type Phase } from "../domain";
import EventTimeline from "./EventTimeline.vue";
defineProps<{ id: string; phase: Phase; batch: Batch; stale: boolean }>();
defineEmits<{ close: []; inspectVision: [] }>();
const descriptions: Record<Phase, string> = {
  observing: "观察姿态记录",
  recognizing: "扫描图像与检测候选",
  locating: "定位结果与拒绝原因",
  executing: "动作执行记录",
};
</script>
<template>
  <section
    :id="id"
    class="phase-inspector"
    :aria-label="`${PHASE_LABELS[phase]}阶段详情`"
  >
    <div class="section-heading">
      <h2>{{ PHASE_LABELS[phase] }}阶段详情</h2>
      <span class="caption">仅查看</span>
      <button
        class="icon-button"
        aria-label="关闭阶段详情"
        @click="$emit('close')"
      >
        <X :size="18" aria-hidden="true" />
      </button>
    </div>
    <p>{{ descriptions[phase] }}</p>
    <p class="caption">
      {{
        stale
          ? "当前阶段待确认"
          : batch.phase
            ? `当前阶段：${PHASE_LABELS[batch.phase]}`
            : "当前无执行阶段"
      }}
    </p>
    <button
      v-if="phase === 'recognizing'"
      class="button"
      @click="$emit('inspectVision')"
    >
      查看视觉证据
    </button>
    <EventTimeline :batch="batch" :phase="phase" />
  </section>
</template>
