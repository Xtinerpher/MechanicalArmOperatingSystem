<script setup lang="ts">
import { ref, watch } from "vue";
import { colorInfo, type Batch } from "../domain";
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
const conclusions = ref<Record<string, string>>({});
const options = ["实际抓取成功", "实际抓取失败", "目标未摆放", "视觉误检或漏检", "其他"];
const batchId = ref(""),
  inspected = ref(false),
  note = ref(""),
  localError = ref("");
watch(
  () => props.open,
  (open) => {
    if (open) {
      if (batchId.value !== props.batch?.batch_id) {
        conclusions.value = {};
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
  if (props.batch.targets.some(t => !options.includes(conclusions.value[t.color]))) {
    localError.value = "请逐色选择核对结论。";
    return;
  }
  const results = props.batch.targets.map(t => `${colorInfo(t.color).name}：${conclusions.value[t.color]}`);
  const summary = `${results.join("，")}。${note.value.trim()}`;
  if (summary.length > 500) {
    localError.value = "核对结论及说明合计不能超过 500 字。";
    return;
  }
  emit("submit", batchId.value, summary);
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
      <p v-if="batch?.reason">系统判断 · {{ batch.reason }}</p>
      <label v-for="t in batch?.targets" :key="t.target_id">
        {{ colorInfo(t.color).name }} · 人工结论
        <select v-model="conclusions[t.color]" required>
          <option disabled value="">请选择</option>
          <option v-for="option in options" :key="option">{{ option }}</option>
        </select>
      </label>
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
        maxlength="420"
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
