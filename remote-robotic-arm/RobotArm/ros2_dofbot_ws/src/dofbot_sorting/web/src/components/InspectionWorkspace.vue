<script setup lang="ts">
import {
  type Batch,
  type Readiness,
  motionLabel,
  type Scan,
  type ImageKind,
} from "../domain";
import DeviceReadiness from "./DeviceReadiness.vue";
import ScanEvidence from "./ScanEvidence.vue";
import EventTimeline from "./EventTimeline.vue";
defineProps<{
  batch: Batch | null;
  readiness: Readiness | null;
  connected: boolean;
  demo: boolean;
  tab: "devices" | "vision";
  historical: boolean;
  loading: boolean;
  error: string;
}>();
defineEmits<{
  tab: [value: "devices" | "vision"];
  current: [];
  zoom: [scan: Scan, kind: ImageKind];
}>();
</script>
<template>
  <section aria-label="设备与视觉检查">
    <div class="page-head">
      <div>
        <h1>设备与视觉检查</h1>
      </div>
      <button class="button" @click="$emit('current')">返回当前作业</button>
    </div>
    <div class="workspace-tabs" aria-label="检查内容">
      <button
        :aria-pressed="tab === 'devices'"
        @click="$emit('tab', 'devices')"
      >
        设备</button
      ><button :aria-pressed="tab === 'vision'" @click="$emit('tab', 'vision')">
        视觉证据
      </button>
    </div>
    <template v-if="tab === 'devices'"
      ><div class="device-inspection">
        <DeviceReadiness :readiness="readiness" :connected="connected" /></div
    ></template>
    <template v-else
      ><p class="source-context">
        {{ historical ? "历史批次" : "当前批次" }}
        <code>{{ batch?.batch_id || "尚无批次" }}</code>
      </p>
      <p v-if="loading" role="status">正在查询扫描证据…</p>
      <p v-else-if="error" class="error" role="alert">{{ error }}</p>
      <template v-else
        ><ScanEvidence
          :scan="batch?.latest_scan || null"
          :phase="historical ? '历史扫描' : motionLabel(batch?.action_detail || '') || '最近扫描'"
          :stale="!historical && !connected"
          :demo="demo"
          @zoom="(s, k) => $emit('zoom', s, k)" /><EventTimeline
          v-if="batch"
          :batch="batch" /></template
    ></template>
  </section>
</template>
