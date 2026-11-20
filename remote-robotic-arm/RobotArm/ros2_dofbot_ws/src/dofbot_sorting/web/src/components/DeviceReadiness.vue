<script setup lang="ts">
import { computed } from "vue";
import { CheckCircle2, CircleHelp, AlertCircle } from "@lucide/vue";
import { colorInfo, formatTime, type Color, type Readiness } from "../domain";
const props = defineProps<{
  readiness: Readiness | null;
  connected: boolean;
  colors?: Color[];
  compact?: boolean;
}>();
const names = [
  ["camera", "相机"],
  ["inference", "推理服务"],
  ["calibration", "标定"],
  ["arm", "机械臂"],
  ["storage", "存储"],
] as const;
const devices = computed(() =>
  names.map(([id, name]) => ({
    id,
    name,
    data: props.readiness?.devices.find((d) => d.id === id),
  })),
);
</script>
<template>
  <section
    class="device-readiness"
    :class="{ compact }"
    aria-label="设备就绪状态"
  >
    <div class="section-heading">
      <h3>设备就绪</h3>
      <span class="caption">{{
        !connected ? "状态待确认" : readiness?.ready ? "全部已就绪" : "尚未就绪"
      }}</span>
    </div>
    <dl v-if="colors" class="selection-summary">
      <dt>预期目标</dt>
      <dd>
        {{ colors.length }} 件 ·
        {{ colors.map((c) => colorInfo(c).name).join("、") || "尚未选择" }}
      </dd>
    </dl>
    <ul class="device-list">
      <li v-for="device in devices" :key="device.id">
        <component
          :is="
            !connected || !device.data
              ? CircleHelp
              : device.data.ready
                ? CheckCircle2
                : AlertCircle
          "
          :size="17"
          :class="
            !connected || !device.data
              ? 'neutral'
              : device.data.ready
                ? 'success-text'
                : 'warning-text'
          "
          aria-hidden="true"
        /><span class="device-name">{{ device.name }}</span
        ><span class="device-state">{{
          !connected || !device.data
            ? "待确认"
            : device.data.ready
              ? "已就绪"
              : "未就绪"
        }}</span>
        <p v-if="device.data?.reason" class="device-reason">
          {{ device.data.reason }}
        </p>
      </li>
    </ul>
    <p class="caption device-time">
      {{ !connected && readiness ? "连接中断前确认 · " : "最近确认 · "
      }}{{ formatTime(readiness?.checked_at, true) }}
    </p>
  </section>
</template>
