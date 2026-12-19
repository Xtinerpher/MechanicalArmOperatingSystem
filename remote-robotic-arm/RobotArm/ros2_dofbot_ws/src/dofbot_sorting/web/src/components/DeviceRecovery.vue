<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from 'vue';
import type { ConsoleGateway, DeviceStatus } from '../api/gateway';

const props = defineProps<{ gateway: ConsoleGateway; enabled: boolean; active: boolean }>();
const status = ref<DeviceStatus | null>(null);
const ticket = ref('');
const message = ref('');
const busy = ref(false);
let timer: ReturnType<typeof setTimeout>, expiry: ReturnType<typeof setTimeout>;
let closed = false;
watch(() => props.enabled, () => { ticket.value = ''; });
async function poll() {
  try {
    status.value = await props.gateway.deviceStatus!();
  } catch { status.value = null; }
  if (!closed) timer = setTimeout(poll, 800);
}
onMounted(poll);
onUnmounted(() => { closed = true; clearTimeout(timer); clearTimeout(expiry); });
async function run(action: 'inspect' | 'recover') {
  if (busy.value || !props.enabled) return;
  if (action === 'recover' && (!ticket.value || !window.confirm(
    '确认设备静止、夹爪已打开且空载，经过直立姿态到观察位的路径无障碍，人员已离开运动区，可立即断电。现在移动？'
  ))) return;
  const previous = ticket.value;
  busy.value = true;
  ticket.value = '';
  clearTimeout(expiry);
  message.value = action === 'inspect' ? '正在读取六路角度…' : '正在返回观察姿态，请保持安全距离…';
  try {
    const result = await props.gateway.deviceControl!(action, previous);
    if (!result.accepted) message.value = result.reason;
    else if (action === 'inspect') {
      message.value = '检测完成。请核对空载和运动路径，30 秒内可确认恢复。';
      if (props.enabled && !closed) {
        ticket.value = result.request_id;
        expiry = setTimeout(() => { ticket.value = ''; message.value = '检测已过期，请重新检测。'; }, 30000);
      }
    } else message.value = '已复核观察姿态，不会自动续抓。';
  } catch { message.value = '操作结果未知，请现场核对，不要重复下发。'; }
  finally { busy.value = false; }
}
</script>
<template>
  <section class="recovery">
    <h3>关节回读与异常恢复</h3>
    <table>
      <thead><tr><th>关节</th><th>观察位</th><th>最近回读</th><th>偏差</th></tr></thead>
      <tbody><tr v-for="(label,i) in ['J1','J2','J3','J4','J5','夹爪']" :key="label">
        <th>{{label}}</th>
        <template v-if="status?.sample">
          <td>{{status.sample.target[i]}}°</td><td>{{status.sample.angles[i]}}°</td>
          <td>{{status.sample.angles[i] - status.sample.target[i]}}°</td>
        </template>
        <td v-else colspan="3">暂无新回读</td>
      </tr></tbody>
    </table>
    <p v-if="status?.event">最近通信 / 稳定事件：{{ status.event }}</p>
    <p v-if="active">请先结束批次并完成人工核对。</p>
    <p v-else-if="!enabled">需要连接并取得控制权。</p>
    <button class="button" :disabled="!enabled || busy" @click="run('inspect')">重新检测设备</button>
    <button class="button primary" :disabled="!enabled || busy || !ticket" @click="run('recover')">返回观察姿态</button>
    <p role="status">{{message}}</p>
  </section>
</template>
<style scoped>
.recovery { margin: 16px 0; font-size: 14px; overflow-wrap: anywhere; }
table { width: 100%; margin: 10px 0; text-align: right; font-variant-numeric: tabular-nums; }
th,td { padding: 4px; border-bottom: 1px solid var(--line); }
button + button { margin-left: 8px; }
</style>
