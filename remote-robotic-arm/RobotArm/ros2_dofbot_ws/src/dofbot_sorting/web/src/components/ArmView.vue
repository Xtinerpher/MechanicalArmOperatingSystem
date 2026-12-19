<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from "vue";
import * as Three from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import type { ConsoleGateway } from "../api/gateway";
import { createArm } from "../armModel";
import { colorInfo, formatTime, type Batch } from "../domain";
import { useDisplayedResource } from "../composables/useDisplayedResource";

type Point = { x: number; y: number; z: number };
type Step = { angles_deg: number[]; duration_ms: number; phase: string };
type Display = {
  command_id: string; target_id: string; pick_mm: Point;
  batch_state: string; target_state: string; state?: string; reason?: string;
  mode?: string; stage?: number; stage_ms?: number; readback_stage?: number;
  steps?: Step[]; readback?: { angles_deg: number[] }; readback_at?: string;
  gripper_open_deg?: number; gripper_closed_deg?: number; stale?: boolean;
};
const props = defineProps<{ gateway: ConsoleGateway; batch: Batch | null; connected: boolean }>();
const canvasHost = ref<HTMLDivElement>();
const data = shallowRef<Display | null>(null);
const unavailable = useDisplayedResource(
  () => props.gateway.motionDisplay && props.batch ? props.batch.batch_id : null,
  async (batchId, signal) => {
    const value = await props.gateway.motionDisplay!(batchId, signal);
    if (signal.aborted) return;
    const next = value as Display | null;
    if (next !== null && (!next.command_id || !next.target_id ||
        !next.pick_mm || ![next.pick_mm.x, next.pick_mm.y, next.pick_mm.z].every(Number.isFinite)))
      throw new Error("无效的机械臂数据");
    if (next?.readback && !hasAngles(next.readback.angles_deg))
      throw new Error("无效的关节角度");
    received = performance.now();
    data.value = next;
  },
  () => { data.value = null; },
);
const webglError = ref(false);
const reducedMotion = ref(false);
const animateStage = computed(() => {
  const display = data.value;
  if (!display || !props.connected || props.batch?.state !== "running" ||
      props.batch.phase !== "executing" || unavailable.value || reducedMotion.value ||
      display.batch_state !== "running" || display.target_state !== "processing" ||
      display.state !== "running" || display.stale || display.stage === display.readback_stage)
    return null;
  const step = display.steps?.[display.stage ?? -1];
  return step && hasAngles(step.angles_deg) && step.duration_ms > 0 ? step : null;
});
const target = computed(() => props.batch?.targets.find((item) => item.target_id === data.value?.target_id));
const showPoint = computed(() => props.batch?.state !== "running" || props.batch.phase === "executing");
const poseLabel = computed(() => {
  const display = data.value;
  if (!display?.readback) return "暂无关节数据";
  if (display.mode === "demo") return animateStage.value ? "示例动作" : "示例姿态";
  if (display.mode === "dry-run") return "试运行姿态";
  if (unavailable.value || display.stale || !props.connected) return "上次关节读数";
  if (animateStage.value) return "计划动作";
  return display.stage === display.readback_stage ? "实测姿态" : "上次关节读数";
});

function hasAngles(angles: unknown): angles is number[] {
  return Array.isArray(angles) && angles.length === 6 && angles.every(Number.isFinite);
}

let received = 0;
let renderId = 0;
let redraw = () => {};
let resetView = () => {};
let release = () => {};
let draw = () => {};
watch([data, animateStage, showPoint], () => draw(), { flush: "post" });

onMounted(() => {
  const host = canvasHost.value!;
  let renderer: Three.WebGLRenderer;
  try {
    renderer = new Three.WebGLRenderer({ antialias: true });
  } catch {
    webglError.value = true;
    return;
  }
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  host.append(renderer.domElement);
  const scene = new Three.Scene();
  scene.background = new Three.Color(0xe7eeeb);
  const camera = new Three.PerspectiveCamera(42, 1, 1, 2600);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.minDistance = 170;
  controls.maxDistance = 1300;
  controls.maxPolarAngle = Math.PI * 0.51;
  const sky = new Three.HemisphereLight(0xffffff, 0x718081, 2.1);
  const sun = new Three.DirectionalLight(0xfff6e9, 2.1);
  sun.position.set(-220, 420, 230);
  const grid = new Three.GridHelper(480, 16, 0x9cb1b0, 0xc8d6d3);
  scene.add(sky, sun, grid);
  const arm = createArm(scene);

  redraw = () => renderer.render(scene, camera);
  resetView = () => {
    camera.position.set(410, 310, -590);
    controls.target.set(0, 125, -45);
    controls.update();
    redraw();
  };

  draw = () => {
    cancelAnimationFrame(renderId);
    if (document.hidden) return;
    const display = data.value;
    const readback = display?.readback?.angles_deg ?? [90, 90, 90, 90, 90, 30];
    const step = animateStage.value;
    let angles = readback;
    if (step && display) {
      const elapsed = (display.stage_ms ?? 0) + performance.now() - received;
      const fraction = Three.MathUtils.clamp(elapsed / step.duration_ms, 0, 1);
      const prior = (display.stage ?? 0) - 1;
      const planned = display.steps?.[prior]?.angles_deg;
      const start = prior !== display.readback_stage && hasAngles(planned) ? planned : readback;
      angles = start.map((angle, index) => Three.MathUtils.lerp(angle, step.angles_deg[index], fraction));
      if (fraction < 1) renderId = requestAnimationFrame(draw);
    }
    arm.update(angles, display?.gripper_open_deg ?? 30, display?.gripper_closed_deg ?? 120);
    arm.target(showPoint.value ? display?.pick_mm ?? null : null);
    redraw();
  };

  const media = window.matchMedia("(prefers-reduced-motion: reduce)");
  function updatePreference() {
    reducedMotion.value = media.matches;
  }
  updatePreference();
  media.addEventListener("change", updatePreference);
  controls.addEventListener("change", redraw);
  document.addEventListener("visibilitychange", draw);
  const resize = new ResizeObserver(() => {
    if (!host.clientWidth || !host.clientHeight) return;
    camera.aspect = host.clientWidth / host.clientHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(host.clientWidth, host.clientHeight);
    draw();
  });
  resize.observe(host);
  resetView();
  release = () => {
    cancelAnimationFrame(renderId);
    resize.disconnect();
    document.removeEventListener("visibilitychange", draw);
    media.removeEventListener("change", updatePreference);
    controls.dispose();
    grid.dispose();
    arm.dispose();
    renderer.dispose();
    renderer.domElement.remove();
  };
});
onBeforeUnmount(() => release());
</script>

<template>
  <div class="monitor-pane">
    <div v-if="webglError" class="image-stage" role="status">浏览器无法显示三维视图。</div>
    <div v-else ref="canvasHost" class="image-stage arm-canvas" aria-label="机械臂三维模型"></div>
    <div class="phase-bar">
      <span role="status">
        {{ poseLabel }} <template v-if="data?.readback_at">· {{ formatTime(data.readback_at, true) }}</template>
      </span>
      <button v-if="!webglError" type="button" class="inline-link" @click="resetView">复位视角</button>
    </div>
    <p v-if="data && showPoint" class="motion-position">
      <strong>{{ target ? colorInfo(target.color).name : "当前目标" }}</strong>
      · 基座坐标（{{ data.pick_mm.x.toFixed(1) }}, {{ data.pick_mm.y.toFixed(1) }}, {{ data.pick_mm.z.toFixed(1) }}）毫米
    </p>
    <p v-if="data?.reason" class="motion-position">{{ data.reason }}</p>
  </div>
</template>
