import { createHash } from "node:crypto";
import { copyFile, cp, mkdir, readFile, writeFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const require = createRequire(import.meta.url);
const runtime = new URL("./dist/", pathToFileURL(require.resolve("@sherpaw/asr/package.json")));
const destination = fileURLToPath(new URL("../public/voice/sherpa/", import.meta.url));
const upstream = process.argv[2] || "https://huggingface.co";
const revision = "204ad334e2e683fd295359930cc16fc0432a23ac";
const modelUrl = new URL(
  "/csukuangfj/sherpa-onnx-streaming-zipformer-zh-14M-2023-02-23/resolve/" + revision + "/",
  upstream,
);
const assets = {
  "encoder-epoch-99-avg-1.int8.onnx": "1c556ea57cec304e55ec4b72e52c1cc098bb01476ed7d90f3de939fe126487b1",
  "decoder-epoch-99-avg-1.int8.onnx": "22f123bb8cba9b38974b3df18a3f45e7081f4985ebb2e075d9f21f618c468bbf",
  "joiner-epoch-99-avg-1.int8.onnx": "a7cf9d82757bdcf786059454495a9ca95e4bd7347f72473fc08d794475c36169",
  "tokens.txt": "8b294db9045d6e5f94647f4c1eec1af4da143a75053c399611444b378ff966ac",
};

await mkdir(destination, { recursive: true });
for (const [name, expected] of Object.entries(assets)) {
  const hash = (bytes) => createHash("sha256").update(bytes).digest("hex");
  const target = join(destination, name);
  const existing = await readFile(target).catch((error) => {
    if (error.code !== "ENOENT") throw error;
  });
  if (existing && hash(existing) === expected) continue;
  const response = await fetch(new URL(name, modelUrl), { signal: AbortSignal.timeout(180000) });
  if (!response.ok) throw new Error(name + ": HTTP " + response.status);
  const bytes = Buffer.from(await response.arrayBuffer());
  if (hash(bytes) !== expected) throw new Error(name + ": SHA-256 校验失败");
  await writeFile(target, bytes);
}
await cp(runtime, join(destination, "runtime"), { recursive: true });
await copyFile(new URL("../LICENSE", runtime), join(destination, "LICENSE"));
console.log("已准备离线语音资源 " + destination);
