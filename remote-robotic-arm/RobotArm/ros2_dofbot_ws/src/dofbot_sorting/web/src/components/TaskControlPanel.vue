<script setup lang="ts">
import { Square, Plus, ArrowUpRight } from "@lucide/vue";
import { isActive, type Batch } from "../domain";
defineProps<{
  batch: Batch;
  canControl: boolean;
  busy: boolean;
  controlReason: string;
}>();
defineEmits<{ stop: []; review: []; prepare: []; record: [] }>();
</script>
<template>
  <section class="task-control" aria-label="批次操作">
    <div class="section-heading">
      <h3>批次操作</h3>
      <button class="inline-link" @click="$emit('record')">
        批次详情<ArrowUpRight :size="14" aria-hidden="true" />
      </button>
    </div>
    <template v-if="batch.state === 'running'"
      ><button
        class="button danger-action control-main"
        :disabled="!canControl"
        @click="$emit('stop')"
      >
        <Square :size="15" aria-hidden="true" />{{
          busy ? "正在提交…" : "停止批次"
        }}
      </button>
      <p class="caption">停止选择新目标，等待当前动作结束。</p></template
    >
    <template v-else-if="batch.state === 'stopping'"
      ><button class="button control-main" disabled>正在停止…</button>
      <p class="caption">等待当前动作结束并确认状态。</p></template
    >
    <template v-else-if="batch.state === 'needs_review'"
      ><p class="error">{{ batch.reason || "设备或执行结果尚未确认。" }}</p>
      <button
        class="button control-main"
        :disabled="!canControl"
        @click="$emit('review')"
      >
        现场检查后关闭
      </button></template
    >
    <template v-else-if="!isActive(batch)"
      ><button
        class="button primary control-main"
        :disabled="!canControl"
        @click="$emit('prepare')"
      >
        <Plus :size="16" aria-hidden="true" />新建批次
      </button>
      <p class="caption">保留本批结果，新批次须重新检查就绪状态。</p></template
    >
    <p v-if="!canControl" class="control-reason">{{ controlReason }}</p>
  </section>
</template>
