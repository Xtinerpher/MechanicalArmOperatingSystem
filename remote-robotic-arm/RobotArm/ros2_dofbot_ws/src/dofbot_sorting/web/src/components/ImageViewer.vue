<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { Maximize2, PanelRightClose, PanelRightOpen } from "@lucide/vue";
import { formatTime, type ImageKind, type Scan } from "../domain";
import { sameOriginUrl } from "../api/http";
import SceneView from "./SceneView.vue";

const props = withDefaults(
  defineProps<{
    scan: Scan | null;
    phase: string;
    stale: boolean;
    panel: boolean;
    demo: boolean;
    expanded?: boolean;
    initialKind?: ImageKind;
    showPanelToggle?: boolean;
    historical?: boolean;
  }>(),
  { showPanelToggle: true },
);
const emit = defineEmits<{
  togglePanel: [];
  zoom: [scan: Scan, kind: ImageKind];
}>();
const kind = ref<ImageKind>(props.initialKind || "annotated"),
  view = ref<"image" | "arm">("image");
const imageError = ref(""),
  imagePending = ref(false),
  verifiedScan = ref<Scan | null>(null);
let request = 0,
  controller: AbortController | null = null,
  objectUrl: string | null = null;
function releaseImage() {
  if (objectUrl) URL.revokeObjectURL(objectUrl);
  objectUrl = null;
}
watch(
  () =>
    [props.scan?.scan_id, props.scan?.[kind.value]?.url, kind.value] as const,
  async () => {
    const sequence = ++request;
    controller?.abort();
    releaseImage();
    verifiedScan.value = null;
    imageError.value = "";
    imagePending.value = false;
    if (!props.scan) return;
    if (props.demo) {
      verifiedScan.value = props.scan;
      return;
    }
    const scan = props.scan,
      image = scan[kind.value],
      selectedKind = kind.value;
    if (!image) {
      imageError.value = scan.reason || "该次扫描的图片不可用。";
      return;
    }
    controller = new AbortController();
    const localController = controller;
    const timeout = setTimeout(() => localController.abort(), 6000);
    imagePending.value = true;
    try {
      const url = sameOriginUrl(image.url, location.origin);
      const response = await fetch(url, {
        credentials: "same-origin",
        cache: "no-store",
        redirect: "error",
        signal: localController.signal,
      });
      if (
        !response.ok ||
        !/^image\/(jpeg|png|webp)(?:;|$)/i.test(
          response.headers.get("content-type") || "",
        )
      )
        throw new Error("图片不可用，或服务返回了错误内容。");
      const blob = await response.blob();
      if (sequence !== request) return;
      const candidateUrl = URL.createObjectURL(blob);
      try {
        const decodedImage = new Image();
        decodedImage.src = candidateUrl;
        await decodedImage.decode();
        if (
          decodedImage.naturalWidth !== image.width ||
          decodedImage.naturalHeight !== image.height
        )
          throw new Error("图片尺寸与扫描记录不一致。");
      } catch (e) {
        URL.revokeObjectURL(candidateUrl);
        throw e;
      }
      if (sequence !== request) {
        URL.revokeObjectURL(candidateUrl);
        return;
      }
      objectUrl = candidateUrl;
      verifiedScan.value = {
        ...scan,
        [selectedKind]: { ...image, url: objectUrl },
      };
    } catch (e) {
      if (sequence === request)
        imageError.value = localController.signal.aborted
          ? "图片读取超时。"
          : (e as Error).message;
    } finally {
      clearTimeout(timeout);
      if (sequence === request) imagePending.value = false;
    }
  },
  { immediate: true },
);
onBeforeUnmount(() => {
  request++;
  controller?.abort();
  releaseImage();
});
const metadata = computed(() => props.scan?.[kind.value]);
function zoom() {
  if (verifiedScan.value && props.scan) emit("zoom", props.scan, kind.value);
}
</script>

<template>
  <section
    class="visual"
    :class="{ 'visual-expanded': expanded }"
    aria-label="主展示区"
  >
    <div v-if="!expanded && !historical" class="visual-heading">
      <div class="view-tabs" aria-label="主展示内容">
        <button
          type="button"
          :aria-pressed="view === 'image'"
          @click="view = 'image'"
        >
          识别画面
        </button>
        <button
          type="button"
          :aria-pressed="view === 'arm'"
          @click="view = 'arm'"
        >
          机械臂三维
        </button>
      </div>
      <button
        v-if="showPanelToggle !== false"
        class="icon-button"
        type="button"
        :aria-label="panel ? '收起辅助信息' : '展开辅助信息'"
        :aria-expanded="panel"
        @click="emit('togglePanel')"
      >
        <PanelRightClose v-if="panel" :size="17" /><PanelRightOpen
          v-else
          :size="17"
        />
      </button>
    </div>
    <template v-if="view === 'image'">
      <div class="image-tools">
        <div class="segment" aria-label="图像类型">
          <button
            type="button"
            :aria-pressed="kind === 'annotated'"
            @click="kind = 'annotated'"
          >
            标注图</button
          ><button
            type="button"
            :aria-pressed="kind === 'original'"
            @click="kind = 'original'"
          >
            原图
          </button>
        </div>
        <button
          v-if="!expanded"
          type="button"
          class="icon-button"
          aria-label="放大"
          :disabled="!verifiedScan"
          @click="zoom"
        >
          <Maximize2 :size="17" />
        </button>
      </div>
      <div v-if="imageError || imagePending" class="image-stage">
        <p :class="{ error: imageError }" role="status">
          {{ imagePending ? "正在读取图像…" : imageError }}
        </p>
      </div>
      <SceneView
        v-else
        :scan="verifiedScan"
        :kind="kind"
        :stale="stale"
        :demo="demo"
      />
      <div class="phase-bar">
        <span role="status">{{ phase }}</span>
        <div class="image-meta">
          <details class="image-info">
            <summary>图像信息</summary>
            <dl class="version-list">
              <dt>扫描编号</dt>
              <dd>
                <code>{{ scan?.scan_id || "尚未生成" }}</code>
              </dd>
              <dt>采集时间</dt>
              <dd>{{ formatTime(scan?.captured_at, true) }}</dd>
              <dt>图像空间</dt>
              <dd>{{ metadata?.image_space_id || "尚无记录" }}</dd>
              <dt>图像尺寸</dt>
              <dd>
                {{
                  metadata
                    ? `${metadata.width} × ${metadata.height} px`
                    : "尚无记录"
                }}
              </dd>
              <dt>模型版本</dt>
              <dd>{{ scan?.model_version || "尚无记录" }}</dd>
              <dt>标定版本</dt>
              <dd>{{ scan?.calibration_version || "尚无记录" }}</dd>
            </dl>
          </details>
        </div>
      </div>
    </template>
    <div v-else class="arm-stage"><h3>暂无关节数据</h3></div>
  </section>
</template>
