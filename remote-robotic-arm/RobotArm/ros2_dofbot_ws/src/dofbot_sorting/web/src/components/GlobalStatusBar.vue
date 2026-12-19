<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { RefreshCw, Wifi, WifiOff, Square, ShieldCheck, X } from "@lucide/vue";
import { isActive, type Batch } from "../domain";
import StatusBadge from "./StatusBadge.vue";
const statusRoot = ref<HTMLElement | null>(null);
let observer: ResizeObserver | null = null;
onMounted(() => {
  if (!statusRoot.value) return;
  observer = new ResizeObserver(() => {
    const element = statusRoot.value;
    if (element) document.documentElement.style.setProperty("--global-status-height", `${getComputedStyle(element).position === "sticky" ? element.getBoundingClientRect().height : 0}px`);
  });
  observer.observe(statusRoot.value);
});
onBeforeUnmount(() => { observer?.disconnect(); document.documentElement.style.removeProperty("--global-status-height"); });
const props = defineProps<{
  batch: Batch | null;
  connected: boolean;
  loading: boolean;
  canControl: boolean;
  roleLabel: string;
  busy: boolean;
  uncertain: boolean;
  message: string;
  voiceDisconnected?: boolean;
  pendingResult: { action: string; batch_id: string } | null;
  claimable: boolean;
  configured: boolean;
}>();
defineEmits<{
  claim: [];
  release: [];
  refresh: [];
  stop: [];
  review: [];
  current: [];
  dismissVoiceWarning: [];
}>();
const connectionLabel = computed(() =>
  props.loading ? "正在连接" : props.connected ? "服务已连接" : "连接待确认",
);
</script>
<template>
  <div ref="statusRoot" class="global-status">
    <header class="topline">
      <div
        class="connection-state"
        :data-tone="connected ? 'success' : 'neutral'"
      >
        <Wifi v-if="connected" :size="16" aria-hidden="true" /><WifiOff
          v-else
          :size="16"
          aria-hidden="true"
        /><span>{{ connectionLabel }}</span>
      </div>
      <button
        v-if="batch"
        class="current-batch-link text-button"
        @click="$emit('current')"
      >
        <span class="mono" :title="batch.batch_id">{{ batch.batch_id }}</span
        ><StatusBadge :state="batch.state" /><span v-if="!connected" class="caption">此前状态</span>
      </button>
      <div class="session">
        <slot />
        <ShieldCheck :size="16" aria-hidden="true" /><span>{{ roleLabel }}</span
        ><button
          v-if="claimable"
          class="text-button"
          :disabled="!connected || busy || uncertain"
          @click="$emit('claim')"
        >
          申请控制权</button
        ><button
          v-if="canControl && !isActive(batch)"
          class="text-button"
          @click="$emit('release')"
        >
          释放控制权
        </button>
      </div>
      <button
        v-if="batch?.state === 'running'"
        class="button danger-action global-stop"
        :disabled="!canControl"
        @click="$emit('stop')"
      >
        <Square :size="14" aria-hidden="true" />停止批次
      </button>
    </header>
    <div class="global-notices" aria-live="polite">
      <div v-if="voiceDisconnected" class="notice danger" role="alert">
        <strong>语音已断开，请使用网页停止按钮</strong>
        <button
          type="button"
          class="icon-button"
          aria-label="关闭语音断开提示"
          @click="$emit('dismissVoiceWarning')"
        ><X :size="18" aria-hidden="true" /></button>
      </div>
      <div
        v-if="message || uncertain || (!connected && !loading)"
        class="notice"
      >
        <div>
          <strong>{{
            uncertain
              ? "控制结果待核对"
              : !connected
                ? "连接不可用"
                : "操作未完成"
          }}</strong
          ><span>{{ message || "当前状态待确认，请勿重复提交控制。" }}</span>
        </div>
        <button
          v-if="configured"
          class="button"
          :disabled="loading || busy"
          @click="$emit('refresh')"
        >
          <RefreshCw :size="15" aria-hidden="true" />重新查询
        </button>
      </div>
      <div v-if="pendingResult" class="notice">
        <div>
          <strong>请求已接受</strong
          ><span>等待批次 {{ pendingResult.batch_id }} 的服务端状态。</span>
        </div>
      </div>
      <div v-if="batch?.state === 'needs_review'" class="notice danger">
        <div>
          <strong>需现场核对 · 已阻止新动作</strong
          ><span>{{ batch.reason || "设备或执行结果尚未确认。" }}</span>
        </div>
        <button class="button" :disabled="!canControl" @click="$emit('review')">
          现场检查后关闭
        </button>
      </div>
      <div v-if="batch?.state === 'stopping'" class="notice">
        <div>
          <strong>正在停止</strong><span>等待当前动作结束，已禁止新目标。</span>
        </div>
        <button class="text-button" @click="$emit('current')">
          查看当前作业
        </button>
      </div>
    </div>
  </div>
</template>
