<script setup lang="ts">
import { colorInfo, TARGET_LABELS, type Target } from "../domain";
defineProps<{ targets: Target[] }>();
</script>
<template>
  <div class="targets">
    <details v-for="target in targets" :key="target.target_id" class="target">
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
  </div>
</template>
