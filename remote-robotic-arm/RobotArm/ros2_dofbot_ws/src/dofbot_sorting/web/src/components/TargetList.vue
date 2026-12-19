<script setup lang="ts">
import { colorInfo, TARGET_LABELS, type Target, type GraspAttempt, graspLabel } from "../domain";
const props = defineProps<{ targets: Target[]; attempts?: GraspAttempt[]; selectable?: boolean; selectedId?: string }>();
defineEmits<{ select: [id: string] }>();
function label(t: Target) {
  const rows = props.attempts?.filter(a => a.target_id === t.target_id);
  if (!rows?.length) return TARGET_LABELS[t.state];
  const last = rows[rows.length - 1];
  const text = t.state === "processing" ? graspLabel(last) : t.state === "completed" ? "抓取成功" : TARGET_LABELS[t.state];
  return `${text} · ${rows.length} 次`;
}
</script>
<template>
  <div class="targets">
    <div
      v-for="target in targets"
      :key="target.target_id"
      class="target-entry"
      :class="{ 'selected-target': selectedId === target.target_id }"
    >
      <details class="target">
        <summary>
          <span class="target-name"
            ><span class="swatch" :data-color="target.color"></span
            >{{ colorInfo(target.color).name
            }}<small>{{ colorInfo(target.color).category }}</small></span
          >
          <span class="target-state" :class="target.state">{{
            label(target)
          }}</span>
        </summary>
        <div class="target-details">
          <p>
            目标 <code>{{ target.target_id }}</code>
          </p>
          <p>{{ target.reason || "尚无处理说明。" }}</p>
          <p v-if="target.scan_id">
            扫描 <code>{{ target.scan_id }}</code>
          </p>
          <p v-if="target.command_id">
            动作 <code>{{ target.command_id }}</code>
          </p>
          <p v-if="!attempts && target.recheck_count !== null">
            专门复查 {{ target.recheck_count }} 次
          </p>
        </div>
      </details>
      <button
        v-if="selectable"
        class="target-evidence inline-link"
        :aria-pressed="selectedId === target.target_id"
        @click="
          $emit(
            'select',
            selectedId === target.target_id ? '' : target.target_id,
          )
        "
      >
        {{ selectedId === target.target_id ? "取消事件筛选" : "关联事件" }}
      </button>
    </div>
  </div>
</template>
