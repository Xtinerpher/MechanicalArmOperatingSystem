<script setup lang="ts">
import { ref, watch } from "vue";
import { X } from "@lucide/vue";
import {
  formatTime,
  hasAnomaly,
  type Batch,
  type Scan,
  type ImageKind,
} from "../domain";
import StatusBadge from "./StatusBadge.vue";
import ResultTable from "./ResultTable.vue";
import GraspReport from "./GraspReport.vue";
import TargetList from "./TargetList.vue";
import EventTimeline from "./EventTimeline.vue";
import ImageViewer from "./ImageViewer.vue";
const props = defineProps<{
  batch: Batch | null;
  id: string;
  loading: boolean;
  error: string;
  demo: boolean;
}>();
defineEmits<{
  close: [];
  retry: [];
  inspect: [];
  zoom: [scan: Scan, kind: ImageKind];
}>();
const targetId = ref("");
watch(
  () => props.id,
  () => {
    targetId.value = "";
  },
);
</script>
<template>
  <aside class="batch-details" aria-label="批次详情" tabindex="-1">
    <div class="detail-heading">
      <div>
        <span class="caption">批次详情</span>
        <h2 class="mono">{{ id }}</h2>
      </div>
      <button
        class="icon-button"
        aria-label="关闭批次详情"
        @click="$emit('close')"
      >
        <X :size="18" />
      </button>
    </div>
    <p v-if="loading" role="status">正在查询批次详情…</p>
    <div v-else-if="error" class="error" role="alert">
      {{ error
      }}<button class="inline-link" @click="$emit('retry')">重新查询</button>
    </div>
    <template v-else-if="batch"
      ><div class="dialog-summary">
        <StatusBadge :state="batch.state" :anomaly="hasAnomaly(batch)" /><time
          :datetime="batch.started_at"
          >{{ formatTime(batch.started_at, true) }}</time
        >
      </div>
      <ResultTable :targets="batch.targets" :verified="!!batch.attempts" />
      <GraspReport :batch="batch" history />
      <div class="section-heading"><h3>目标结果</h3></div>
      <TargetList
        :targets="batch.targets"
        :attempts="batch.attempts"
        selectable
        :selected-id="targetId"
        @select="targetId = $event"
      />
      <section
        v-if="hasAnomaly(batch) || batch.review_note || batch.reason"
        class="record-anomaly"
      >
        <h3>异常与处理说明</h3>
        <p v-if="batch.machine_reason || batch.reason">{{ batch.machine_reason || batch.reason }}</p>
        <p v-if="batch.review_note">人工核对 · {{ batch.review_note }}</p>
        <p v-if="!batch.reason && !batch.review_note" class="caption">
          具体原因见目标与关联事件。
        </p>
      </section>
      <EventTimeline
        :batch="batch"
        :target-id="targetId"
        @clear="targetId = ''"
      />
      <section class="record-image">
        <div class="section-heading">
          <h3>最近扫描</h3>
          <button class="inline-link" @click="$emit('inspect')">
            检查视觉证据
          </button>
        </div>
        <ImageViewer
          :key="batch.batch_id"
          :scan="batch.latest_scan"
          phase="历史扫描"
          :stale="false"
          :demo="demo"
          @zoom="(s, k) => $emit('zoom', s, k)"
        />
      </section>
    </template>
  </aside>
</template>
