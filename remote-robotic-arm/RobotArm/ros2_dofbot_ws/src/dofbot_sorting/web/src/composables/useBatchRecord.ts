import { onBeforeUnmount, ref, shallowRef, watch, type Ref } from "vue";
import type { ConsoleGateway } from "../api/gateway";
import type { Batch } from "../domain";

/** Inspection selection is independent of the coordinator's active batch. */
export function useBatchRecord(
  gateway: ConsoleGateway,
  id: Readonly<Ref<string>>,
) {
  const record = shallowRef<Batch | null>(null),
    loading = ref(false),
    error = ref("");
  let sequence = 0;
  async function load() {
    const request = ++sequence,
      batchId = id.value;
    record.value = null;
    error.value = "";
    loading.value = !!batchId;
    if (!batchId) return;
    try {
      const result = await gateway.batch(batchId);
      if (request !== sequence) return;
      if (result.batch_id !== batchId)
        throw new Error("服务返回的批次编号与请求不一致。");
      record.value = result;
    } catch (e) {
      if (request === sequence) error.value = (e as Error).message;
    } finally {
      if (request === sequence) loading.value = false;
    }
  }
  watch(id, load, { immediate: true });
  onBeforeUnmount(() => sequence++);
  return { record, loading, error, reload: load };
}
