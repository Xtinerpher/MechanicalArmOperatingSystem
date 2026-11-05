<script setup lang="ts">
import { computed, onMounted, shallowRef, ref } from "vue";
import { createGateway } from "./api/http";
import { UnconfiguredGateway, type ConsoleGateway } from "./api/gateway";
import ConsoleApp from "./components/ConsoleApp.vue";
const gateway = shallowRef<ConsoleGateway | null>(null),
  pollInterval = ref(1000),
  error = ref("");
onMounted(async () => {
  try {
    const result = await createGateway();
    gateway.value = result.gateway;
    pollInterval.value = result.pollIntervalMs;
  } catch (e) {
    error.value = (e as Error).message;
    gateway.value = new UnconfiguredGateway();
  }
});
</script>
<template>
  <ConsoleApp
    v-if="gateway"
    :gateway="gateway"
    :poll-interval="pollInterval"
    :configuration-error="error"
  />
  <div v-else class="startup" role="status">正在读取服务配置…</div>
</template>
