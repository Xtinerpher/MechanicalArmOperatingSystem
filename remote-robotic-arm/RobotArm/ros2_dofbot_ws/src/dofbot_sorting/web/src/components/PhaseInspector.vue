<script setup lang="ts">
import { X } from "@lucide/vue";
import { PHASE_LABELS, type Batch, type Phase } from "../domain";
import EventTimeline from "./EventTimeline.vue";
defineProps<{ id: string; phase: Phase; batch: Batch; stale: boolean }>();
defineEmits<{ close: []; inspectVision: [] }>();
const descriptions: Record<Phase, string> = {
  observing: "查看返回观察姿态及相关批次事件。",
  recognizing: "查看扫描图像、检测候选与识别事件。",
  locating:
    "查看定位相关事件和不可处理原因；像素坐标不代表已验证的毫米定位结果。",
  executing:
    "查看动作执行事件；动作完成仅表示控制序列结束，实际投放结果须现场核验。",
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
          ? "当前实际阶段待确认，以下为已取得的记录。"
          : batch.phase
            ? `当前实际阶段：${PHASE_LABELS[batch.phase]}。`
            : "当前没有可确认的执行阶段。"
      }}选择阶段仅查看说明与记录，不改变分拣流程。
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
