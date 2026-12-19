<script setup lang="ts">
import { computed } from "vue";
import {
  PHASE_LABELS,
  TARGET_LABELS,
  colorInfo,
  formatTime,
  uniqueEvents,
  type Batch,
  type Phase,
} from "../domain";
const props = defineProps<{ batch: Batch; targetId?: string; phase?: Phase }>();
defineEmits<{ clear: [] }>();
const events = computed(() =>
  uniqueEvents(props.batch.events).filter(
    (e) =>
      (!props.targetId || e.target_id === props.targetId) &&
      (!props.phase || e.phase === props.phase),
  ),
);
function title(event: Batch["events"][number]) {
  if (event.scope === "target") {
    const t = props.batch.targets.find((t) => t.target_id === event.target_id);
    if (props.batch.attempts && event.state === "completed" && t) return `${colorInfo(t.color).name} · 抓取成功`;
    return `${t ? colorInfo(t.color).name : "目标"} · ${TARGET_LABELS[event.state as keyof typeof TARGET_LABELS] || event.state}`;
  }
  return event.phase ? PHASE_LABELS[event.phase] : event.state;
}
</script>
<template>
  <section
    class="event-panel"
    :aria-label="phase ? `${PHASE_LABELS[phase]}阶段事件` : '批次事件'"
  >
    <div class="section-heading">
      <h2>
        {{
          phase
            ? `${PHASE_LABELS[phase]}阶段事件`
            : targetId
              ? "目标关联事件"
              : "批次事件"
        }}
      </h2>
      <span class="caption">{{ events.length }} 条 · 最新在前</span
      ><button v-if="targetId" class="inline-link" @click="$emit('clear')">
        查看全部事件
      </button>
    </div>
    <p v-if="targetId" class="caption">
      目标 <code>{{ targetId }}</code>
    </p>
    <p v-if="!events.length" class="empty-inline">
      {{
        phase
          ? "暂无该阶段记录。"
          : targetId
            ? "此目标尚无关联事件。"
            : "暂无事件。"
      }}
    </p>
    <ol v-else class="event-timeline">
      <li v-for="event in events.slice(0, 2)" :key="event.event_id">
        <time :datetime="event.occurred_at">{{
          formatTime(event.occurred_at)
        }}</time>
        <div>
          <strong>{{ title(event) }}</strong>
          <p v-if="event.reason">{{ event.reason }}</p>
          <details class="event-ids">
            <summary>关联编号</summary>
            <p>
              事件 <code>{{ event.event_id }}</code>
            </p>
            <p v-if="event.target_id">
              目标 <code>{{ event.target_id }}</code>
            </p>
            <p v-if="event.scan_id">
              扫描 <code>{{ event.scan_id }}</code>
            </p>
            <p v-if="event.command_id">
              动作 <code>{{ event.command_id }}</code>
            </p>
          </details>
        </div>
      </li>
    </ol>
    <details v-if="events.length > 2" class="all-events">
      <summary>展开其余 {{ events.length - 2 }} 条事件</summary>
      <ol class="event-timeline">
        <li v-for="event in events.slice(2)" :key="event.event_id">
          <time :datetime="event.occurred_at">{{
            formatTime(event.occurred_at)
          }}</time>
          <div>
            <strong>{{ title(event) }}</strong>
            <p v-if="event.reason">{{ event.reason }}</p>
            <p class="caption">
              事件 <code>{{ event.event_id }}</code>
            </p>
            <p v-if="event.target_id" class="caption">
              目标 <code>{{ event.target_id }}</code>
            </p>
            <p v-if="event.scan_id" class="caption">
              扫描 <code>{{ event.scan_id }}</code>
            </p>
            <p v-if="event.command_id" class="caption">
              动作 <code>{{ event.command_id }}</code>
            </p>
          </div>
        </li>
      </ol>
    </details>
  </section>
</template>
