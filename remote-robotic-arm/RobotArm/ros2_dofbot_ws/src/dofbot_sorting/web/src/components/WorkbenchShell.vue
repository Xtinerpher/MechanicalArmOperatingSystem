<script setup lang="ts">
import { ref } from "vue";
import {
  Boxes,
  Plus,
  ScanLine,
  SlidersHorizontal,
  History,
  Menu,
  X,
} from "@lucide/vue";
import { hasAnomaly, type Batch } from "../domain";
import type { Workspace } from "../composables/useViewContext";
import StatusBadge from "./StatusBadge.vue";
defineProps<{
  view: Workspace;
  recent: Batch[];
  loading: boolean;
  canPrepare: boolean;
  href: (view: Workspace) => string;
}>();
const emit = defineEmits<{
  navigate: [view: Workspace];
  prepare: [];
  record: [id: string];
}>();
const menuOpen = ref(false);
const items = [
  { id: "run" as const, label: "分拣作业", icon: ScanLine },
  { id: "inspect" as const, label: "设备与视觉检查", icon: SlidersHorizontal },
  { id: "records" as const, label: "运行记录", icon: History },
];
function follow(event: MouseEvent, view: Workspace) {
  if (
    event.button ||
    event.metaKey ||
    event.ctrlKey ||
    event.shiftKey ||
    event.altKey
  )
    return;
  event.preventDefault();
  menuOpen.value = false;
  emit("navigate", view);
}
</script>
<template>
  <a class="skip-link" href="#workspace-content">跳至工作区</a>
  <div class="shell" :class="{ 'navigation-open': menuOpen }">
    <button
      class="mobile-menu icon-button"
      type="button"
      :aria-expanded="menuOpen"
      aria-controls="workbench-navigation"
      aria-label="展开主导航"
      @click="menuOpen = !menuOpen"
    >
      <Menu :size="20" />
    </button>
    <aside id="workbench-navigation" class="sidebar" aria-label="主导航">
      <div class="brand">
        <Boxes :size="24" aria-hidden="true" /><span
          >分拣工作台<small>智能机械臂</small></span
        ><button
          v-if="menuOpen"
          class="icon-button mobile-close"
          aria-label="收起主导航"
          @click="menuOpen = false"
        >
          <X :size="18" />
        </button>
      </div>
      <button
        class="new-button"
        type="button"
        :disabled="!canPrepare"
        @click="
          menuOpen = false;
          emit('prepare');
        "
      >
        <Plus :size="16" aria-hidden="true" />新建批次
      </button>
      <nav class="nav">
        <a
          v-for="item in items"
          :key="item.id"
          class="nav-button"
          :class="{ selected: view === item.id }"
          :href="href(item.id)"
          :aria-current="view === item.id ? 'page' : undefined"
          @click="follow($event, item.id)"
          ><component :is="item.icon" :size="18" aria-hidden="true" /><span>{{
            item.label
          }}</span></a
        >
      </nav>
      <div class="recent-list">
        <div class="recent-title">最近批次</div>
        <button
          v-for="batch in recent"
          :key="batch.batch_id"
          class="recent"
          type="button"
          @click="
            menuOpen = false;
            emit('record', batch.batch_id);
          "
        >
          <span class="recent-id" :title="batch.batch_id">{{
            batch.batch_id
          }}</span
          ><StatusBadge :state="batch.state" :anomaly="hasAnomaly(batch)" />
        </button>
        <p v-if="!recent.length" class="caption">
          {{ loading ? "正在查询…" : "尚无可用记录" }}
        </p>
      </div>
      <p class="sidebar-note">
        动作完成表示执行序列结束，实际投放结果须现场核验。
      </p>
    </aside>
    <div class="main-column">
      <slot name="status" />
      <main id="workspace-content" class="main" tabindex="-1"><slot /></main>
    </div>
  </div>
</template>
