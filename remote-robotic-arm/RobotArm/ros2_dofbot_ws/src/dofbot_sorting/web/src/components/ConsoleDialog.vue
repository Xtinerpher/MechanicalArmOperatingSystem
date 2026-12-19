<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { X } from "@lucide/vue";
const props = defineProps<{ open: boolean; title: string; wide?: boolean }>();
const emit = defineEmits<{ close: [] }>();
const dialog = ref<HTMLDialogElement | null>(null);
const titleId = useId();
let origin: HTMLElement | null = null;
watch(
  () => props.open,
  (open) => {
    if (open && !dialog.value?.open) {
      origin =
        document.activeElement instanceof HTMLElement
          ? document.activeElement
          : null;
      dialog.value?.showModal();
    } else if (!open && dialog.value?.open) {
      dialog.value?.close();
      void nextTick(
        () => origin?.isConnected && origin.focus({ preventScroll: true }),
      );
    }
  },
  { flush: "post" },
);
function backdrop(e: MouseEvent) {
  if (!dialog.value || e.target !== dialog.value) return;
  const b = dialog.value.getBoundingClientRect();
  if (
    e.clientX < b.left ||
    e.clientX > b.right ||
    e.clientY < b.top ||
    e.clientY > b.bottom
  )
    emit("close");
}
onBeforeUnmount(() => dialog.value?.close());
</script>
<template>
  <dialog
    ref="dialog"
    class="dialog"
    :class="{ 'dialog-wide': wide }"
    :aria-labelledby="titleId"
    @cancel.prevent="emit('close')"
    @close="emit('close')"
    @click="backdrop"
  >
    <div class="dialog-head">
      <h2 :id="titleId">{{ title }}</h2>
      <button
        type="button"
        class="icon-button"
        aria-label="关闭对话框"
        @click="emit('close')"
      >
        <X :size="17" />
      </button>
    </div>
    <slot />
  </dialog>
</template>
