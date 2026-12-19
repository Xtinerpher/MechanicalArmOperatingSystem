import { computed, onBeforeUnmount, onMounted, ref } from "vue";

type VoiceSession = {
  audio: AudioContext;
  stream?: MediaStream;
  track?: MediaStreamTrack;
  worker?: Worker;
  source?: MediaStreamAudioSourceNode;
  microphone?: AudioWorkletNode;
};

const voiceAsset = (name: string) =>
  new URL("voice/" + name, new URL(import.meta.env.BASE_URL, location.origin + "/"));

export function useVoiceInput(
  onTranscript: (text: string) => void,
  onDisconnect: () => void,
) {
  const state = ref<"off" | "loading" | "listening">("off");
  const error = ref("");
  const enabled = computed(() => state.value !== "off");
  const unavailable = !window.isSecureContext
    ? "当前地址无法使用麦克风，请通过本机转发打开工作台。"
    : !navigator.mediaDevices?.getUserMedia || !window.AudioWorkletNode
      ? "当前浏览器无法使用语音输入。"
      : "";
  let session: VoiceSession | null = null;

  function stop() {
    const current = session;
    session = null;
    state.value = "off";
    current?.worker?.terminate();
    current?.stream?.getTracks().forEach((track) => track.stop());
    current?.source?.disconnect();
    current?.microphone?.disconnect();
    if (current) void current.audio.close().catch(() => {});
  }

  function failed(current: VoiceSession, message: string) {
    if (session !== current) return;
    const wasListening = state.value === "listening";
    stop();
    error.value = message;
    if (wasListening) onDisconnect();
  }

  function disconnected(current: VoiceSession) {
    if (session !== current) return;
    stop();
    error.value = "语音已断开，请重新开启语音。";
    onDisconnect();
  }

  async function startCapture(current: VoiceSession) {
    try {
      await current.audio.audioWorklet.addModule(voiceAsset("microphone-worklet.js").href);
      if (session !== current || !current.stream || !current.worker) return;
      current.source = current.audio.createMediaStreamSource(current.stream);
      current.microphone = new AudioWorkletNode(current.audio, "sorting-microphone", {
        channelCount: 1,
        channelCountMode: "explicit",
        numberOfOutputs: 0,
      });
      current.microphone.onprocessorerror = () => disconnected(current);
      current.microphone.port.onmessage = ({ data }: MessageEvent<Float32Array>) => {
        if (session === current)
          current.worker!.postMessage({ type: "audio", samples: data }, [data.buffer]);
      };
      current.source.connect(current.microphone);
      state.value = "listening";
    } catch {
      failed(current, "无法采集麦克风音频。");
    }
  }

  async function start() {
    if (session || unavailable) return;
    error.value = "";
    let current: VoiceSession;
    try {
      current = { audio: new AudioContext({ sampleRate: 16000 }) };
    } catch {
      error.value = "无法初始化浏览器音频。";
      return;
    }
    session = current;
    state.value = "loading";
    try {
      const resume = current.audio.resume();
      // Keep a rejection handled while the browser waits for permission.
      void resume.catch(() => {});
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: false, autoGainControl: false, noiseSuppression: false },
      });
      if (session !== current) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      current.stream = stream;
      current.track = stream.getAudioTracks()[0];
      if (!current.track || current.track.readyState === "ended")
        return disconnected(current);
      current.track.addEventListener("ended", () => disconnected(current), { once: true });
      await resume;
      if (session !== current) return;
      if (current.audio.sampleRate < 16000) throw new Error("unsupported sample rate");
      const worker = new Worker(voiceAsset("speech-worker.js"));
      current.worker = worker;
      worker.onmessage = ({ data }) => {
        if (session !== current) return;
        if (data.type === "ready") void startCapture(current);
        if (data.type === "transcript" && state.value === "listening") onTranscript(data.text);
        if (data.type === "error")
          failed(current, "语音识别不可用，请检查离线语音资源。");
      };
      worker.onerror = () => failed(current, "无法加载离线语音识别程序。");
      worker.postMessage({ type: "initialize" });
    } catch (cause) {
      failed(current, cause instanceof DOMException && cause.name === "NotAllowedError"
        ? "麦克风权限未授予，请检查浏览器权限后重试。"
        : "麦克风不可用，请检查设备后重试。");
    }
  }

  async function verifyDevice() {
    const current = session;
    const id = current?.track?.getSettings().deviceId;
    if (!current || !id) return;
    try {
      const devices = await navigator.mediaDevices.enumerateDevices();
      if (!devices.some((device) => device.kind === "audioinput" && device.deviceId === id))
        disconnected(current);
    } catch {
      // The track's ended event also covers device removal.
    }
  }

  onMounted(() => {
    navigator.mediaDevices?.addEventListener("devicechange", verifyDevice);
    window.addEventListener("pagehide", stop);
  });
  onBeforeUnmount(() => {
    navigator.mediaDevices?.removeEventListener("devicechange", verifyDevice);
    window.removeEventListener("pagehide", stop);
    stop();
  });

  return { state, enabled, error, unavailable, start, stop };
}
