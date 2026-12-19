<script setup lang="ts">
import { onBeforeUnmount, ref } from "vue";
import type { ConsoleGateway } from "../api/gateway";
import { formatTime, type Scan } from "../domain";
import { useDisplayedResource } from "../composables/useDisplayedResource";
import SceneView from "./SceneView.vue";

const props = defineProps<{ gateway: ConsoleGateway; sample: Scan | null }>();
const src = ref("");
const updatedAt = ref("");
function reset() {
  if (src.value) URL.revokeObjectURL(src.value);
  src.value = updatedAt.value = "";
}
const unavailable = useDisplayedResource(
  () => props.gateway.cameraPreview ? "camera" : null,
  async (_, signal) => {
    const frame = await props.gateway.cameraPreview!(signal);
    if (signal.aborted || updatedAt.value === frame.updatedAt) return;
    const next = URL.createObjectURL(frame.image);
    try {
      const image = new Image();
      image.src = next;
      await image.decode();
      if (signal.aborted) return;
      reset();
      src.value = next;
      updatedAt.value = frame.updatedAt;
    } finally {
      if (src.value !== next) URL.revokeObjectURL(next);
    }
  },
  reset,
);
onBeforeUnmount(reset);
</script>

<template>
  <div class="monitor-pane">
    <template v-if="sample">
      <SceneView :scan="sample" kind="original" demo />
      <div class="phase-bar"><span>示例画面</span></div>
    </template>
    <template v-else>
      <div class="image-stage" :class="{ stale: unavailable }">
        <img v-if="src" :src="src" class="scene" alt="机械臂相机画面" />
        <p v-else role="status">
          {{ unavailable || !gateway.cameraPreview ? "实时相机不可用" : "正在连接相机…" }}
        </p>
        <span v-if="src && unavailable" class="stale-mark" role="status">画面已中断</span>
      </div>
      <div class="phase-bar"><span v-if="updatedAt">画面更新 {{ formatTime(updatedAt, true) }}</span></div>
    </template>
  </div>
</template>
