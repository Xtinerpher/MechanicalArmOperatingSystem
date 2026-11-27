import { onMounted, onUnmounted, ref, watch, type WatchSource } from "vue";

/** One in-flight read, scoped to the visible view and its current batch. */
export function useDisplayedResource(
  key: WatchSource<string | null>,
  read: (key: string, signal: AbortSignal) => Promise<void>,
  reset: () => void,
  interval = 200,
) {
  const visible = ref(false);
  const unavailable = ref(false);
  function visibility() {
    visible.value = !document.hidden;
  }
  onMounted(() => {
    visibility();
    document.addEventListener("visibilitychange", visibility);
  });
  onUnmounted(() => document.removeEventListener("visibilitychange", visibility));

  watch([key, visible], ([current, showing], previous, cleanup) => {
    if (current !== previous[0]) reset();
    if (!showing) unavailable.value = true;
    if (!current || !showing) return;
    const controller = new AbortController();
    let timeout: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        await read(current!, controller.signal);
        if (!controller.signal.aborted) unavailable.value = false;
      } catch {
        if (!controller.signal.aborted) unavailable.value = true;
      } finally {
        if (!controller.signal.aborted) {
          timeout = setTimeout(load, unavailable.value ? 1000 : interval);
        }
      }
    }
    cleanup(() => {
      controller.abort();
      clearTimeout(timeout);
    });
    unavailable.value = false;
    void load();
  }, { immediate: true });
  return unavailable;
}
