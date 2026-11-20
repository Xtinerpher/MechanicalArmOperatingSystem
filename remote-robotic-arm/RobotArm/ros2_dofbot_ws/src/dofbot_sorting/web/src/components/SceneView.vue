<script setup lang="ts">
import { computed } from "vue";
import type { ImageKind, Scan } from "../domain";
const props = defineProps<{
  scan: Scan | null;
  kind: ImageKind;
  stale?: boolean;
  demo: boolean;
}>();
const image = computed(() => props.scan?.[props.kind]);
</script>

<template>
  <div class="image-stage" :class="{ stale }">
    <template v-if="!scan"
      ><div class="waiting-image">
        <h3>尚无扫描画面</h3>
        <p>当前尚未取得可查看的扫描图像。</p>
      </div></template
    >
    <template v-else-if="demo"
      ><svg
        class="scene"
        viewBox="0 0 800 600"
        role="img"
        :aria-label="`${kind === 'annotated' ? '示意标注图' : '示意原图'}，扫描 ${scan.scan_id}`"
      >
        <rect width="800" height="600" fill="#e9eae5" />
        <path d="M60 63H743V541H60Z" fill="#f1f1eb" />
        <path
          d="M60 63h35M60 63v35M743 63h-35M743 63v35M60 541h35M60 541v-35M743 541h-35M743 541v-35"
          stroke="#b9beb4"
          stroke-width="3"
          fill="none"
        />
        <g>
          <polygon points="198,244 264,218 309,251 241,279" fill="#83a2cb" />
          <polygon points="198,244 241,279 241,330 198,296" fill="#577eaf" />
          <polygon points="241,279 309,251 309,303 241,330" fill="#3d6497" />
          <polygon points="478,361 543,335 585,368 519,396" fill="#e3c665" />
          <polygon points="478,361 519,396 519,447 478,412" fill="#c4a344" />
          <polygon points="519,396 585,368 585,420 519,447" fill="#a88c35" />
          <polygon points="557,174 605,155 638,180 588,200" fill="#9aacc1" />
          <polygon points="557,174 588,200 588,236 557,211" fill="#849bb6" />
          <polygon points="588,200 638,180 638,216 588,236" fill="#6786ab" />
        </g>
        <g v-if="kind === 'annotated'" fill="none" stroke-width="2.4">
          <rect x="174" y="203" width="147" height="146" stroke="#315f9e" />
          <rect x="455" y="320" width="143" height="143" stroke="#937224" />
          <rect x="542" y="141" width="108" height="108" stroke="#315f9e" />
        </g>
        <g
          v-if="kind === 'annotated'"
          font-family="Segoe UI,Microsoft YaHei,sans-serif"
          font-size="18"
        >
          <rect x="174" y="173" width="147" height="29" fill="#315f9e" />
          <text x="182" y="194" fill="#fff">blue 0.96 · d1</text>
          <rect x="455" y="290" width="157" height="29" fill="#937224" />
          <text x="463" y="311" fill="#fff">yellow 0.91 · d2</text>
          <rect x="522" y="111" width="147" height="29" fill="#315f9e" />
          <text x="530" y="132" fill="#fff">blue 0.41 · d3</text>
        </g>
      </svg></template
    >
    <img
      v-else-if="image"
      class="scene"
      :src="image.url"
      :width="image.width"
      :height="image.height"
      :alt="`${kind === 'annotated' ? '标注图' : '原图'}，扫描 ${scan.scan_id}`"
    />
    <div v-if="stale && scan" class="stale-mark">此前画面</div>
  </div>
</template>
