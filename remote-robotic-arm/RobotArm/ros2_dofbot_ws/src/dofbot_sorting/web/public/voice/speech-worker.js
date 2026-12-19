const sampleRate = 16000;
const asset = (name) => new URL("sherpa/" + name, self.location.href);

async function readAsset(name) {
  const response = await fetch(asset(name), {
    credentials: "same-origin",
    redirect: "error",
    signal: AbortSignal.timeout(30000),
  });
  if (!response.ok) throw new Error("无法加载语音资源 " + name);
  return new Uint8Array(await response.arrayBuffer());
}

let recognizer;
let stream;

async function initialize() {
  const { initASRModule, createOnlineRecognizer } = await import(asset("runtime/index.js").href);
  const model = {
    encoder: "encoder-epoch-99-avg-1.int8.onnx",
    decoder: "decoder-epoch-99-avg-1.int8.onnx",
    joiner: "joiner-epoch-99-avg-1.int8.onnx",
  };
  const tokens = "tokens.txt";
  const names = [...Object.values(model), tokens];
  const [runtime, ...files] = await Promise.all([
    initASRModule(),
    ...names.map(readAsset),
  ]);
  for (const [index, name] of names.entries())
    runtime.FS_createDataFile("/", name, files[index], true, false, true);
  const hotwords = "hotwords.txt";
  runtime.FS_createDataFile("/", hotwords, new TextEncoder().encode("红 色\n绿 色\n蓝 色\n黄 色\n分 拣\n"), true, false, true);
  recognizer = createOnlineRecognizer(runtime, {
    featConfig: { sampleRate, featureDim: 80 },
    modelConfig: {
      transducer: model, tokens, provider: "cpu", numThreads: 1, debug: 0, modelingUnit: "cjkchar",
    },
    decodingMethod: "modified_beam_search",
    maxActivePaths: 8,
    hotwordsFile: hotwords,
    hotwordsScore: 4.0,
    enableEndpoint: 1,
    rule1MinTrailingSilence: 2.4,
    rule2MinTrailingSilence: 1.0,
    rule3MinUtteranceLength: 20,
  });
  if (!recognizer.handle) throw new Error("无法初始化中文语音模型");
  stream = recognizer.createStream();
  self.postMessage({ type: "ready" });
}

self.onmessage = async ({ data }) => {
  try {
    if (data.type === "initialize") {
      await initialize();
    } else if (data.type === "audio" && stream) {
      stream.acceptWaveform(sampleRate, data.samples);
      while (recognizer.isReady(stream)) recognizer.decode(stream);
      if (recognizer.isEndpoint(stream)) {
        const { text } = recognizer.getResult(stream);
        recognizer.reset(stream);
        if (text.trim()) self.postMessage({ type: "transcript", text });
      }
    }
  } catch (error) {
    self.postMessage({ type: "error", message: String(error) });
    self.close();
  }
};
