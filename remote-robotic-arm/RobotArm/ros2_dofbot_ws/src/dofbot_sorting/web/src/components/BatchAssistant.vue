<script setup lang="ts">
import { computed, ref } from "vue";
import { ArrowUpRight } from "@lucide/vue";
import {
  colorInfo,
  countResults,
  formatTime,
  PHASE_LABELS,
  TARGET_LABELS,
  uniqueEvents,
  type Batch,
} from "../domain";
import TargetList from "./TargetList.vue";
import ResultTable from "./ResultTable.vue";
const props = defineProps<{ batch: Batch }>();
const emit = defineEmits<{ record: [id: string] }>();
const detail = ref<"task" | "detections" | "events">("task");
const events = computed(() => uniqueEvents(props.batch.events));
const tabs = [
  ["task", "任务"],
  ["detections", "识别"],
  ["events", "事件"],
] as const;
function eventTitle(event: Batch["events"][number]) {
  if (event.scope === "target") {
    const target = props.batch.targets.find(
      (t) => t.target_id === event.target_id,
    );
    return `${target ? colorInfo(target.color).name : "目标"} · ${TARGET_LABELS[event.state as keyof typeof TARGET_LABELS] || event.state}`;
  }
  return event.phase ? PHASE_LABELS[event.phase] : event.state;
}
</script>
<template>
  <aside class="assistant" aria-label="批次辅助信息">
    <div class="detail-tabs" aria-label="辅助信息分类">
      <button
        v-for="[key, label] in tabs"
        :key="key"
        type="button"
        :aria-pressed="detail === key"
        @click="detail = key"
      >
        {{ label }}
      </button>
    </div>
    <template v-if="detail === 'task'">
      <div class="block-head">
        <strong>预期目标</strong
        ><span class="caption"
          >{{ countResults(batch.targets).completed }} /
          {{ batch.targets.length }} 动作完成</span
        >
      </div>
      <TargetList :targets="batch.targets" /><ResultTable
        :targets="batch.targets"
        compact
      />
      <div class="block-head">
        <strong>最新动态</strong
        ><button class="inline-link" type="button" @click="detail = 'events'">
          全部事件
        </button>
      </div>
      <div class="activity">
        <div
          v-for="event in events.slice(0, 2)"
          :key="event.event_id"
          class="event"
        >
          <time>{{ formatTime(event.occurred_at) }}</time>
          <p>
            {{ eventTitle(event)
            }}<span class="caption">{{ event.reason }}</span>
          </p>
        </div>
        <p v-if="!events.length" class="caption">暂无事件。</p>
      </div>
    </template>
    <template v-else-if="detail === 'detections'">
      <div class="block-head">
        <strong>扫描候选</strong
        ><span class="caption"
          >共 {{ batch.latest_scan?.detections.length || 0 }} 个</span
        >
      </div>
      <template v-if="batch.latest_scan"
        ><p class="caption">来自 {{ batch.latest_scan.scan_id }}</p>
        <p v-if="batch.latest_scan.status !== 'OK'" class="error">
          {{ batch.latest_scan.reason || batch.latest_scan.status }}
        </p>
        <table class="detection-table">
          <thead>
            <tr>
              <th>候选</th>
              <th>颜色</th>
              <th>置信度</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="candidate in batch.latest_scan.detections"
              :key="candidate.detection_id"
            >
              <td>{{ candidate.detection_id }}</td>
              <td>{{ colorInfo(candidate.color).name }}</td>
              <td>{{ candidate.score.toFixed(2) }}</td>
            </tr>
          </tbody>
        </table>
        <details class="secondary-info">
          <summary>图像与版本</summary>
          <dl class="version-list">
            <dt>模型版本</dt>
            <dd>{{ batch.latest_scan.model_version || "尚无记录" }}</dd>
            <dt>标定版本</dt>
            <dd>{{ batch.latest_scan.calibration_version || "尚无记录" }}</dd>
            <dt>扫描状态</dt>
            <dd>{{ batch.latest_scan.status }}</dd>
          </dl>
        </details>
      </template>
      <p v-else class="caption">等待首次扫描。</p>
    </template>
    <template v-else
      ><div class="block-head">
        <strong>批次事件</strong><span class="caption">最新在前</span>
      </div>
      <div class="activity">
        <div v-for="event in events" :key="event.event_id" class="event">
          <time>{{ formatTime(event.occurred_at) }}</time>
          <p>
            {{ eventTitle(event)
            }}<span class="caption">{{ event.reason }}</span
            ><span class="caption"
              ><code>{{ event.event_id }}</code></span
            ><span v-if="event.scan_id" class="caption"
              >扫描 {{ event.scan_id }}</span
            ><span v-if="event.command_id" class="caption"
              >动作 {{ event.command_id }}</span
            >
          </p>
        </div>
        <p v-if="!events.length" class="caption">暂无事件。</p>
      </div></template
    >
    <button
      class="inline-link detail-link"
      type="button"
      @click="emit('record', batch.batch_id)"
    >
      批次详情<ArrowUpRight :size="14" />
    </button>
  </aside>
</template>
