<script setup lang="ts">
import { BATCH_LABELS, type BatchState } from "../domain";
defineProps<{ state: BatchState; anomaly?: boolean }>();
</script>

<template>
  <span class="status-line">
    <span class="status-badge" :data-tone="BATCH_LABELS[state][1]">{{
      BATCH_LABELS[state][0]
    }}</span>
    <span v-if="anomaly" class="status-badge status-badge-danger">异常</span>
  </span>
</template>
