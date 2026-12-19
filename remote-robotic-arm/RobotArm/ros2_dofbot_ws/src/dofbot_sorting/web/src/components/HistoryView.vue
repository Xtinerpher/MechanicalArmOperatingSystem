<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { CircleAlert, Search } from "@lucide/vue";
import {
  BATCH_LABELS,
  BATCH_STATES,
  countResults,
  formatTime,
  hasAnomaly,
  type BatchState,
  type HistoryPage,
  type HistoryQuery,
} from "../domain";
import type { ConsoleGateway } from "../api/gateway";
import StatusBadge from "./StatusBadge.vue";
const props = defineProps<{ gateway: ConsoleGateway; query: HistoryQuery }>();
const emit = defineEmits<{
  record: [id: string];
  query: [value: HistoryQuery];
}>();
const query = computed(() => props.query);
function change(patch: Partial<HistoryQuery>, filter = true) {
  emit("query", {
    ...query.value,
    ...patch,
    page: filter ? 1 : patch.page || query.value.page,
  });
}
const result = ref<HistoryPage | null>(null),
  error = ref(""),
  loading = ref(false);
let sequence = 0,
  timer: ReturnType<typeof setTimeout> | undefined;
const pages = computed(() =>
  Math.max(1, Math.ceil((result.value?.total || 0) / query.value.page_size)),
);
function counts(batch: HistoryPage["items"][number]) {
  const c = countResults(batch.targets);
  return `${batch.attempts ? "抓取成功" : "动作完成"} ${c.completed} · 失败 ${c.failed} · 跳过 ${c.skipped} · 未知 ${c.unknown}`;
}
async function load() {
  const seq = ++sequence;
  error.value = "";
  loading.value = true;
  if (query.value.from && query.value.to && query.value.from > query.value.to) {
    error.value = "开始日期不能晚于结束日期。";
    result.value = null;
    loading.value = false;
    return;
  }
  try {
    const value = await props.gateway.history({ ...query.value });
    if (seq !== sequence) return;
    if (
      value.page !== query.value.page ||
      value.page_size !== query.value.page_size
    )
      throw new Error("历史分页响应与请求不一致。");
    result.value = value;
  } catch (e) {
    if (seq === sequence) {
      error.value = (e as Error).message;
      result.value = null;
    }
  } finally {
    if (seq === sequence) loading.value = false;
  }
}
watch(
  () => props.query,
  () => {
    sequence++;
    clearTimeout(timer);
    timer = setTimeout(load, 200);
  },
  { deep: true },
);
void load();
onBeforeUnmount(() => {
  sequence++;
  clearTimeout(timer);
});
</script>
<template>
  <section aria-label="运行记录">
    <div class="page-head">
      <div class="title-group">
        <h1>运行记录</h1>
        <span class="caption">{{ result?.total ?? "—" }} 个批次</span>
      </div>
    </div>
    <form class="filters" @submit.prevent="load">
      <label class="search"
        >批次编号<span class="search-field"
          ><Search :size="16" /><input
            :value="query.search"
            @input="
              change({ search: ($event.target as HTMLInputElement).value })
            "
            type="search"
            placeholder="查找批次编号"
            aria-label="批次编号" /></span></label
      ><label title="按批次开始日期筛选（上海时间）"
        >开始日期<input
          :value="query.from"
          @input="change({ from: ($event.target as HTMLInputElement).value })"
          type="date"
          aria-label="开始日期" /></label
      ><label title="按批次开始日期筛选（上海时间）"
        >结束日期<input
          :value="query.to"
          @input="change({ to: ($event.target as HTMLInputElement).value })"
          type="date"
          aria-label="结束日期" /></label
      ><label
        >状态<select
          :value="query.state"
          @change="
            change({
              state: ($event.target as HTMLSelectElement).value as
                BatchState | '',
            })
          "
          aria-label="批次状态"
        >
          <option value="">全部状态</option>
          <option v-for="state in BATCH_STATES" :key="state" :value="state">
            {{ BATCH_LABELS[state][0] }}
          </option>
        </select></label
      ><button
        type="button"
        class="button"
        :class="{ 'anomaly-selected': query.anomaly }"
        :aria-pressed="query.anomaly"
        @click="change({ anomaly: !query.anomaly })"
      >
        <CircleAlert :size="16" />仅看异常
      </button>
    </form>
    <p v-if="error" class="error" role="alert">
      {{ error }}
      <button class="inline-link" type="button" @click="load">重新查询</button>
    </p>
    <div class="history-table" :aria-busy="loading">
      <table>
        <thead>
          <tr>
            <th>批次编号</th>
            <th>开始时间</th>
            <th>批次状态</th>
            <th>目标结果</th>
            <th><span class="sr-only">操作</span></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="batch in result?.items" :key="batch.batch_id">
            <td>{{ batch.batch_id }}</td>
            <td>
              <time :datetime="batch.started_at">{{
                formatTime(batch.started_at, true)
              }}</time>
            </td>
            <td>
              <StatusBadge :state="batch.state" :anomaly="hasAnomaly(batch)" />
            </td>
            <td>{{ counts(batch) }}</td>
            <td>
              <button
                class="inline-link"
                :data-record-id="batch.batch_id"
                type="button"
                @click="emit('record', batch.batch_id)"
              >
                查看
              </button>
            </td>
          </tr>
          <tr v-if="!result?.items.length">
            <td colspan="5" class="empty">
              {{
                loading
                  ? "正在查询…"
                  : error
                    ? "记录未能取得"
                    : "没有符合条件的批次。"
              }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="pagination">
      <span class="caption">共 {{ result?.total ?? "—" }} 条 · 每页 4 条</span>
      <div>
        <button
          class="button"
          type="button"
          :disabled="loading || query.page <= 1"
          @click="change({ page: query.page - 1 }, false)"
        >
          上一页</button
        ><span>{{ query.page }} / {{ pages }}</span
        ><button
          class="button"
          type="button"
          :disabled="loading || !result || query.page >= pages"
          @click="change({ page: query.page + 1 }, false)"
        >
          下一页
        </button>
      </div>
    </div>
  </section>
</template>
