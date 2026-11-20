<script setup lang="ts">
import { computed } from "vue";
import { ArrowRight } from "@lucide/vue";
import { COLORS, validColors, type Color, type Readiness } from "../domain";
import DeviceReadiness from "./DeviceReadiness.vue";
const props = defineProps<{
  readiness: Readiness | null;
  connected: boolean;
  canControl: boolean;
  claimable: boolean;
  busy: boolean;
  controlReason: string;
  roleLabel: string;
}>();
const colors = defineModel<Color[]>("colors", { required: true });
defineEmits<{ start: []; claim: [] }>();
const ready = computed(() => props.connected && props.readiness?.ready);
</script>
<template>
  <form class="preparation-panel" @submit.prevent="$emit('start')">
    <div class="section-heading">
      <h2>准备批次</h2>
      <span class="caption">{{ roleLabel }}</span>
    </div>
    <fieldset>
      <legend>本次实际放置的颜色 <span class="caption">每色一块</span></legend>
      <div class="color-options">
        <label
          v-for="color in COLORS"
          :key="color.id"
          class="color-option"
          :class="{ checked: colors.includes(color.id) }"
          ><input
            v-model="colors"
            :value="color.id"
            type="checkbox"
            name="expected_colors"
          /><span class="swatch" :data-color="color.id"></span
          ><span
            >{{ color.name }}<small>{{ color.category }}</small></span
          ></label
        >
      </div>
    </fieldset>
    <p v-if="!validColors(colors)" class="error" role="status">
      请选择一至四种不同颜色。
    </p>
    <section class="placement">
      <h3>摆放要求</h3>
      <ul v-if="readiness?.placement_instructions.length">
        <li v-for="line in readiness.placement_instructions" :key="line">
          {{ line }}
        </li>
      </ul>
      <p v-else class="caption">尚未取得现场工作区与允许朝向说明。</p>
    </section>
    <DeviceReadiness
      :readiness="readiness"
      :connected="connected"
      :colors="colors"
      compact
    />
    <div class="control-footer">
      <p v-if="!canControl" class="control-reason">{{ controlReason }}</p>
      <p v-else-if="!ready" class="control-reason">
        设备尚未全部就绪，请核对上方原因。
      </p>
      <button
        v-if="claimable"
        class="button"
        type="button"
        :disabled="!connected || busy"
        @click="$emit('claim')"
      >
        申请控制权</button
      ><button
        class="button primary"
        type="submit"
        :disabled="!canControl || !ready || !validColors(colors)"
      >
        {{ busy ? "正在提交…" : "启动批次"
        }}<ArrowRight :size="16" aria-hidden="true" />
      </button>
    </div>
  </form>
</template>
