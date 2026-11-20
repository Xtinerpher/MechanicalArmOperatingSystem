<script setup lang="ts">
import { type Scan, type ImageKind } from "../domain";
import ImageViewer from "./ImageViewer.vue";
import DetectionCandidates from "./DetectionCandidates.vue";
defineProps<{
  scan: Scan | null;
  phase: string;
  stale: boolean;
  demo: boolean;
}>();
defineEmits<{ zoom: [scan: Scan, kind: ImageKind] }>();
</script>
<template>
  <div class="scan-evidence">
    <ImageViewer
      :key="scan?.scan_id"
      :scan="scan"
      :phase="phase"
      :stale="stale"
      :panel="false"
      :demo="demo"
      historical
      @zoom="(s, k) => $emit('zoom', s, k)"
    /><DetectionCandidates :scan="scan" />
  </div>
</template>
