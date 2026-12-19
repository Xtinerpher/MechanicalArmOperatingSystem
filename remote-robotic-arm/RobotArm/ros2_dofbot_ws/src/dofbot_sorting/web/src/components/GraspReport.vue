<script setup lang="ts">
import { computed } from "vue";
import { colorInfo, graspLabel, type Batch, type Color } from "../domain";
const props = defineProps<{ batch: Batch; stale?: boolean; history?: boolean }>();
const attempts = computed(() => props.batch.attempts ?? []);
const latest = computed(() => attempts.value[attempts.value.length - 1]);
const count = (color: Color) => attempts.value.filter(a => a.color === color).length;
const names = (colors: Color[]) => [...new Set(colors)].map(c => colorInfo(c).name).join("、") || "无";
const detected = computed(() => props.batch.latest_scan?.status === "OK"
  ? names(props.batch.latest_scan.detections.map(d => d.color)) : "暂无有效画面");
</script>
<template>
  <section v-if="batch.attempts" class="grasp-report" aria-label="抓取反馈">
    <div class="line" role="status">
      <strong>{{ stale ? '上次记录' : '抓取次数' }} {{ attempts.length }} / {{ batch.max_attempts }}</strong>
      <template v-if="latest">
        <span class="current"><span class="swatch" :data-color="latest.color"></span>
          {{ latest.verification === 'moving' || latest.verification === 'checking' ? '当前' : '最近' }} {{ colorInfo(latest.color).name }} · 第 {{ count(latest.color) }} 次 · {{ graspLabel(latest) }}
        </span>
        <span class="caption">X {{ latest.pick_mm.x.toFixed(1) }}　Y {{ latest.pick_mm.y.toFixed(1) }} mm
          <template v-if="latest.score !== null"> · 置信度 {{ (latest.score * 100).toFixed(1) }}%</template>
        </span>
      </template>
      <span v-if="batch.missing_count" class="caption">证据不足 {{ batch.missing_count }}/3</span>
    </div>
    <div class="line caption">
      <span>目标 {{ names(batch.expected_colors) }}</span>
      <span>复核成功 {{ names(batch.targets.filter(t => t.state === 'completed').map(t => t.color)) }}</span>
      <span>最近画面 {{ detected }}</span>
    </div>
    <details v-if="attempts.length" :open="history">
      <summary>逐次抓取记录</summary>
      <div v-for="a in attempts" :key="a.command_id" class="attempt">
        <strong>#{{ a.attempt_no }}　{{ colorInfo(a.color).name }} · {{ graspLabel(a) }}</strong>
        <span class="caption">X {{ a.pick_mm.x.toFixed(1) }}　Y {{ a.pick_mm.y.toFixed(1) }} mm
          <template v-if="a.score !== null"> · {{ (a.score * 100).toFixed(1) }}%</template>
        </span>
        <div class="line">
          <a :href="`/api/v1/images/${encodeURIComponent(a.before_scan_id)}/annotated`" target="_blank" rel="noopener">抓前画面</a>
          <a v-if="a.after_scan_id" :href="`/api/v1/images/${encodeURIComponent(a.after_scan_id)}/annotated`" target="_blank" rel="noopener">复核画面</a>
        </div>
      </div>
    </details>
    <small>抓取成功依据连续两次视觉复核，实际落桶需现场核验。</small>
  </section>
</template>
<style scoped>
.grasp-report { padding: 10px 14px; background: #f4f8fb; border: 1px solid #d9e4ed; border-radius: 10px; display: grid; gap: 6px; font-size: 14px; }
.line, .current, .attempt { display: flex; flex-wrap: wrap; align-items: center; gap: 5px 18px; }
.current { gap: 7px; font-weight: 600; }
.attempt { padding: 9px 0; border-top: 1px solid #d9e4ed; }
summary, a { cursor: pointer; color: #155596; }
small { color: #52667a; }
</style>
