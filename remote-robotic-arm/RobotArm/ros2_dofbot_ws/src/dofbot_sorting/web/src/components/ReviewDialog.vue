<script setup lang="ts">
import { ref, watch } from "vue";
import type { Batch } from "../domain";
import ConsoleDialog from "./ConsoleDialog.vue";
const props = defineProps<{
  open: boolean;
  batch: Batch | null;
  canControl: boolean;
  busy: boolean;
  error: string;
}>();
const emit = defineEmits<{
  close: [];
  submit: [batchId: string, note: string];
}>();
const batchId = ref(""),
  inspected = ref(false),
  note = ref(""),
  localError = ref("");
watch(
  () => props.open,
  (open) => {
    if (open) {
      if (batchId.value !== props.batch?.batch_id) {
        inspected.value = false;
        note.value = "";
      }
      batchId.value = props.batch?.batch_id || "";
      localError.value = "";
    }
  },
);
function submit() {
  if (
    !props.canControl ||
    props.batch?.batch_id !== batchId.value ||
    props.batch?.state !== "needs_review"
  ) {
    localError.value = "批次或控制状态已变化，请重新核对后操作。";
    return;
  }
  if (!inspected.value || !note.value.trim()) {
    localError.value = "请确认现场检查并填写处理说明。";
    return;
  }
  emit("submit", batchId.value, note.value.trim());
}
</script>
<template>
  <ConsoleDialog :open="open" title="现场检查后关闭批次" @close="$emit('close')"
    ><form class="review-form" @submit.prevent="submit">
      <p>
        关闭 <code>{{ batchId }}</code> 后保留原异常结果，不会恢复执行。
      </p>
      <p
        v-if="batch?.batch_id !== batchId || batch?.state !== 'needs_review'"
        class="error"
        role="alert"
      >
        批次或状态已变化，原说明已保留，请重新核对。
      </p>
      <p v-if="localError || error" class="error" role="alert">
        {{ localError || error }}
      </p>
      <label class="inspection-checkbox"
        ><input
          v-model="inspected"
          type="checkbox"
          required
          name="inspected"
        />已在现场检查并处理</label
      ><label for="review-note"
        >处理说明 <span class="caption">必填</span></label
      ><textarea
        id="review-note"
        v-model="note"
        required
        name="review_note"
        placeholder="记录检查结果与已采取的处理"
      />
      <div class="dialog-actions">
        <button type="button" class="button" @click="$emit('close')">
          取消</button
        ><button
          type="submit"
          class="button primary"
          :disabled="
            !canControl ||
            busy ||
            batch?.batch_id !== batchId ||
            batch?.state !== 'needs_review'
          "
        >
          {{ busy ? "正在提交…" : "确认关闭批次" }}
        </button>
      </div>
    </form></ConsoleDialog
  >
</template>
