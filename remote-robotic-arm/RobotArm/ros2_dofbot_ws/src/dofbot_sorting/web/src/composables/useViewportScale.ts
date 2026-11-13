import { onBeforeUnmount, onMounted, ref } from "vue";

export const DESIGN_WIDTH = 1440;
export function viewportScale(width: number) {
  return width / DESIGN_WIDTH;
}

/** 固定设计坐标随窗口等比缩放，不在窄窗口重新排列业务区域。 */
export function useViewportScale() {
  const scale = ref(
    viewportScale(document.documentElement.getBoundingClientRect().width),
  );
  const layoutHeight = ref(window.innerHeight / scale.value);
  let observer: ResizeObserver | null = null;
  function update() {
    // 固定滚动条空间后，以根元素内容宽度计算，避免溢出临界点反复缩放。
    scale.value = viewportScale(
      document.documentElement.getBoundingClientRect().width,
    );
    layoutHeight.value = window.innerHeight / scale.value;
  }
  onMounted(() => {
    observer = new ResizeObserver(update);
    observer.observe(document.documentElement);
    window.addEventListener("resize", update);
    update();
  });
  onBeforeUnmount(() => {
    observer?.disconnect();
    window.removeEventListener("resize", update);
  });
  return { scale, layoutHeight };
}
