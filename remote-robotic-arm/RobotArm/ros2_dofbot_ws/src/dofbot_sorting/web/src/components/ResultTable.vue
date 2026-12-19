<script setup lang="ts">
import { computed } from "vue";
import { countResults, type Target } from "../domain";
const props = defineProps<{ targets: Target[]; compact?: boolean; verified?: boolean }>();
const labels = computed(() => [
  ["completed", props.verified ? "抓取成功" : "动作完成"],
  ["failed", "失败"],
  ["skipped", "跳过"],
  ["unknown", "未知"],
] as const);
</script>

<template>
  <table class="count-table" :class="{ compact }">
    <caption class="sr-only">
      目标最终结果数量，单位：件。实际投放结果须现场核验。
    </caption>
    <thead>
      <tr>
        <th
          v-for="[key, label] in labels"
          :key="key"
          :title="
            key === 'completed'
              ? (verified ? '视觉复核通过，实际落桶须现场核验' : '执行序列结束，实际投放结果须现场核验')
              : undefined
          "
        >
          {{ label }}
        </th>
      </tr>
    </thead>
    <tbody>
      <tr>
        <td v-for="[key] in labels" :key="key">
          {{ countResults(props.targets)[key] }}
        </td>
      </tr>
    </tbody>
  </table>
</template>
