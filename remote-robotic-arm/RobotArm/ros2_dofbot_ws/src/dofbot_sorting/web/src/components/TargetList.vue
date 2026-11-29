<script setup lang="ts">
import { colorInfo, TARGET_LABELS, type Target } from "../domain";
defineProps<{ targets: Target[]; selectable?: boolean; selectedId?: string }>();
defineEmits<{ select: [id: string] }>();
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
            TARGET_LABELS[target.state]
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
          <p v-if="target.recheck_count !== null">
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
