<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { colorInfo, type Scan, type ImageKind } from "../domain";

const props = defineProps<{ scan: Scan | null }>();

const selectedId = ref("");
const selected = computed(() =>
  props.scan?.detections.find((d) => d.detection_id === selectedId.value),
);
watch(
  () => props.scan?.scan_id,
  () => {
    selectedId.value = "";
  },
);
</script>
<template>
  <section class="candidate-panel" aria-label="扫描候选">
    <div class="section-heading">
      <h3>扫描候选</h3>
      <span class="caption">{{ scan?.detections.length ?? "—" }} 个</span>
    </div>
    <p v-if="!scan" class="empty-inline">等待首次扫描。</p>
    <template v-else
      ><p class="caption scan-id">
        扫描 <code>{{ scan.scan_id }}</code>
      </p>
      <p v-if="scan.status !== 'OK'" class="error">
        {{ scan.status }} · {{ scan.reason || "本次扫描不可用。" }}
      </p>
      <p v-else-if="!scan.detections.length" class="empty-inline">
        本帧未检出候选，不表示批次已完成。
      </p>
      <div v-if="scan.detections.length" class="table-scroll">
        <table class="detection-table">
          <thead>
            <tr>
              <th>候选</th>
              <th>颜色</th>
              <th>置信度</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="candidate in scan.detections"
              :key="candidate.detection_id"
              :class="{
                'candidate-selected': selectedId === candidate.detection_id,
              }"
            >
              <td>
                <button
                  class="inline-link"
                  :aria-pressed="selectedId === candidate.detection_id"
                  @click="
                    selectedId =
                      selectedId === candidate.detection_id
                        ? ''
                        : candidate.detection_id
                  "
                >
                  {{ candidate.detection_id }}
                </button>
              </td>
              <td>
                <span class="swatch" :data-color="candidate.color"></span
                >{{ colorInfo(candidate.color).name }}
              </td>
              <td>{{ candidate.score.toFixed(2) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-if="selected" class="candidate-detail">
        <strong>候选 {{ selected.detection_id }}</strong>
        <p>校正图像半开框 [{{ selected.bbox_px.join(", ") }}] px</p>
        <p class="caption">仅查看识别证据，不选择执行目标。</p>
      </div>
      <dl class="version-list">
        <dt>扫描状态</dt>
        <dd>{{ scan.status }}</dd>
        <dt>模型版本</dt>
        <dd>{{ scan.model_version || "尚无记录" }}</dd>
        <dt>标定版本</dt>
        <dd>{{ scan.calibration_version || "尚无记录" }}</dd>
      </dl>
    </template>
  </section>
</template>
