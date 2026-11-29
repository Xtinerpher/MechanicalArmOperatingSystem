import { chromium } from "../output/browser-tools/node_modules/playwright/index.mjs";
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { readFile, mkdir, writeFile } from "node:fs/promises";
import { resolve, extname, sep } from "node:path";
import { deflateSync } from "node:zlib";
// No backend is started: all protocol responses below are isolated browser fixtures.
// No request is allowed to leave the temporary loopback origin.
const root = resolve("dist"),
  out = resolve("output/redesign");
await mkdir(out, { recursive: true });
const server = createServer(async (req, res) => {
  try {
    const path = new URL(req.url, "http://test").pathname;
    const file = resolve(
      root,
      ["/", "/monitor", "/records"].includes(path) ? "index.html" : "." + path,
    );
    if (!file.startsWith(root + sep)) throw Error("outside static root");
    res.setHeader(
      "Content-Type",
      {
        ".html": "text/html",
        ".js": "text/javascript",
        ".css": "text/css",
        ".json": "application/json",
      }[extname(file)] || "application/octet-stream",
    );
    res.end(await readFile(file));
  } catch {
    res.statusCode = 404;
    res.end("not found");
  }
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch({ channel: "msedge", headless: true });
const checks = [],
  errors = [];
function check(name, value = true) {
  assert.ok(value, name);
  checks.push(name);
  console.log("PASS", name);
}
async function shot(page, name) {
  const scroll = await page.evaluate(() => ({
    x: window.scrollX,
    y: window.scrollY,
  }));
  await page.evaluate(() => {
    window.scrollTo(0, 0);
    if (
      document.activeElement instanceof HTMLElement &&
      document.activeElement.matches(".skip-link")
    )
      document.activeElement.blur();
  });
  await page.screenshot({ path: resolve(out, `${name}.png`), fullPage: true });
  await page.evaluate(({ x, y }) => window.scrollTo(x, y), scroll);
}
async function label(page, text) {
  await page.evaluate((text) => {
    document.getElementById("test-environment")?.remove();
    const d = document.createElement("div");
    d.id = "test-environment";
    d.textContent = text;
    d.style.cssText =
      "padding:8px 16px;background:#eaf3fb;color:#174e78;font:14px system-ui;border-bottom:1px solid #b8d4e9";
    document.body.prepend(d);
  }, text);
}
async function until(fn) {
  for (let i = 0; i < 50; i++) {
    if (await fn()) return;
    await new Promise((r) => setTimeout(r, 100));
  }
  throw Error("condition timed out");
}
function crc32(b) {
  let c = 0xffffffff;
  for (const n of b) {
    c ^= n;
    for (let k = 0; k < 8; k++) c = (c >>> 1) ^ (c & 1 ? 0xedb88320 : 0);
  }
  return (c ^ 0xffffffff) >>> 0;
}
function png(w, h) {
  const chunk = (t, b) => {
    const a = Buffer.from(t),
      len = Buffer.alloc(4),
      crc = Buffer.alloc(4);
    len.writeUInt32BE(b.length);
    crc.writeUInt32BE(crc32(Buffer.concat([a, b])));
    return Buffer.concat([len, a, b, crc]);
  };
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(w);
  ihdr.writeUInt32BE(h, 4);
  ihdr[8] = 8;
  ihdr[9] = 2;
  return Buffer.concat([
    Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
    chunk("IHDR", ihdr),
    chunk("IDAT", deflateSync(Buffer.alloc((w * 3 + 1) * h, 0))),
    chunk("IEND", Buffer.alloc(0)),
  ]);
}
async function session() {
  const ctx = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    timezoneId: "America/Los_Angeles",
  });
  await ctx.route("**/*", async (route) => {
    if (
      !route
        .request()
        .url()
        .startsWith(base + "/")
    )
      return route.abort();
    return route.continue();
  });
  ctx.on("page", (p) => p.on("pageerror", (e) => errors.push(e.message)));
  return ctx;
}
let ctx;
try {
  ctx = await session();
  const page = await ctx.newPage();
  let demoApi = 0;
  page.on("request", (r) => {
    if (new URL(r.url()).pathname.startsWith("/api/")) demoApi++;
  });
  await page.goto(base + "/?demo=1");
  await page.getByRole("heading", { name: "分拣作业", exact: true }).waitFor();
  for (let k = 0; k < 5; k++) {
    await page.keyboard.press("Tab");
    if (
      await page
        .locator(".skip-link")
        .evaluate((e) => e === document.activeElement)
    )
      break;
  }
  check(
    "F34 键盘可到达跳转工作区入口",
    await page
      .locator(".skip-link")
      .evaluate((e) => e === document.activeElement),
  );
  await page.keyboard.press("Enter");
  check(
    "F34 跳转后焦点进入工作区",
    await page
      .locator("#workspace-content")
      .evaluate((e) => e === document.activeElement),
  );
  await page.keyboard.press("Tab");
  check(
    "F34 键盘焦点有可见外框",
    await page.evaluate(
      () =>
        parseFloat(getComputedStyle(document.activeElement).outlineWidth) >= 2,
    ),
  );
  const fixtures = {};
  fixtures.running = await page.evaluate(() =>
    JSON.parse(localStorage.getItem("sorting-demo-batch")),
  );
  // The initial demo does not save until a scenario is chosen.
  await page.getByLabel("切换演示场景").selectOption("running");
  fixtures.running = await page.evaluate(() =>
    JSON.parse(localStorage.getItem("sorting-demo-batch")),
  );
  for (const [label, phase] of [
    ["观察", "observing"],
    ["识别", "recognizing"],
    ["定位", "locating"],
    ["执行", "executing"],
  ]) {
    const button = page.getByRole("button", {
      name: `${label}：查看阶段说明与记录`,
      exact: true,
    });
    await button.click();
    check(
      `阶段查看 ${label} 可选择且不改当前执行阶段`,
      (await button.getAttribute("aria-pressed")) === "true" &&
        (await page
          .getByRole("region", { name: `${label}阶段详情`, exact: true })
          .isVisible()) &&
        (
          await page.locator(".phase-steps [aria-current=step]").innerText()
        ).includes("执行"),
    );
    if (phase === "recognizing") await shot(page, "demo-phase-recognizing");
  }
  await page.getByRole("button", { name: "关闭阶段详情", exact: true }).click();
  check(
    "关闭阶段详情恢复原按钮焦点",
    await page
      .locator('.phase-step-button[data-phase="executing"]')
      .evaluate((e) => e === document.activeElement),
  );
  const stageButton = page.getByRole("button", {
    name: "观察：查看阶段说明与记录",
    exact: true,
  });
  await stageButton.focus();
  await stageButton.press("Enter");
  check(
    "阶段按钮支持键盘Enter",
    await page
      .getByRole("region", { name: "观察阶段详情", exact: true })
      .isVisible(),
  );
  await page.getByRole("button", { name: "关闭阶段详情", exact: true }).click();
  await shot(page, "demo-running-1440");
  await page.getByRole("button", { name: "机械臂三维", exact: true }).click();
  await page.getByText("示例动作", { exact: true }).waitFor();
  check(
    "F32 三维显示已标注的示例动作，扫描候选仍可查看",
    await page.locator(".arm-canvas canvas").isVisible() &&
      await page.getByText("扫描候选 3 个", { exact: true }).isVisible(),
  );
  await page.getByRole("button", { name: "识别画面", exact: true }).click();
  await page.getByRole("button", { name: "收起辅助信息" }).click();
  check(
    "F31 收起辅助仍可停止与重新展开",
    (await page.getByRole("button", { name: "展开辅助信息" }).isVisible()) &&
      (await page
        .locator(".task-control")
        .getByRole("button", { name: "停止批次", exact: true })
        .isVisible()),
  );
  await page.getByRole("button", { name: "展开辅助信息" }).click();
  await page
    .getByRole("button", { name: "关联事件", exact: true })
    .first()
    .click();
  check(
    "F21/F23 目标选择联动事件",
    await page.getByRole("heading", { name: "目标关联事件" }).isVisible(),
  );
  await page.getByRole("button", { name: "查看全部事件" }).click();
  await page.getByText("扫描候选 3 个", { exact: true }).click();
  check(
    "F20 同帧同色多个候选完整保留",
    (await page.locator(".candidate-panel tbody tr").count()) === 3,
  );
  await page
    .locator(".candidate-panel")
    .getByRole("button", { name: "d3", exact: true })
    .click();
  check(
    "F20 候选只读属性",
    (await page.locator(".candidate-detail strong").innerText()).includes(
      "d3",
    ) &&
      (await page
        .locator(".candidate-selected button")
        .getAttribute("aria-pressed")) === "true",
  );
  for (const scenario of [
    "ready",
    "stopping",
    "review",
    "offline",
    "finished",
    "stopped",
  ]) {
    await page.getByLabel("切换演示场景").selectOption(scenario);
    if (scenario !== "offline")
      fixtures[scenario] = await page.evaluate(() =>
        JSON.parse(localStorage.getItem("sorting-demo-batch")),
      );
    await shot(page, `demo-${scenario}`);
    if (scenario === "review") {
      await page
        .getByRole("button", { name: "现场检查后关闭", exact: true })
        .first()
        .click();
      await page.getByLabel("处理说明", { exact: false }).fill("Demo核对草稿");
      await shot(page, "demo-review-dialog");
      for (let k = 0; k < 10; k++) await page.keyboard.press("Tab");
      check(
        "F34 人工关闭弹窗焦点限制在模态内",
        await page
          .locator("dialog[open]")
          .evaluate((e) => e.contains(document.activeElement)),
      );
      await page.keyboard.press("Escape");
      await page
        .getByRole("button", { name: "现场检查后关闭", exact: true })
        .first()
        .click();
      check(
        "F25 取消后保留同批检查备注",
        (await page.getByLabel("处理说明", { exact: false }).inputValue()) ===
          "Demo核对草稿",
      );
      await page.keyboard.press("Escape");
    }
    if (scenario === "ready") {
      check(
        "F08/F09/F10 准备条件同屏",
        (await page.getByRole("heading", { name: "摆放要求" }).isVisible()) &&
          (await page.getByText("最近确认", { exact: false }).isVisible()),
      );
      const boxes = page.locator("input[name=expected_colors]");
      for (const box of await boxes.all()) await box.uncheck();
      check(
        "F11 零颜色禁止启动",
        await page
          .getByRole("button", { name: "开始任务", exact: true })
          .isDisabled(),
      );
    }
    if (scenario === "offline") {
      await page
        .locator(".nav")
        .getByRole("link", { name: "运行记录", exact: true })
        .click();
      check(
        "F06 跨区持续显示断线",
        await page.getByText("连接不可用", { exact: true }).isVisible(),
      );
      await page
        .locator(".nav")
        .getByRole("link", { name: "分拣作业", exact: true })
        .click();
    }
  }
  await page.getByLabel("切换演示场景").selectOption("running");
  await page
    .locator(".nav")
    .getByRole("link", { name: "设备与视觉检查", exact: true })
    .click();
  await shot(page, "demo-devices");
  await page.getByRole("button", { name: "视觉证据", exact: true }).click();
  await shot(page, "demo-inspection");
  check(
    "P3 图像与候选同屏",
    (await page.locator(".scan-evidence .visual").isVisible()) &&
      (await page.locator(".candidate-panel tbody tr").count()) === 3,
  );
  await page
    .locator(".nav")
    .getByRole("link", { name: "运行记录", exact: true })
    .click();
  await page.getByLabel("批次编号", { exact: true }).fill("20261105");
  await page.waitForTimeout(300);
  const search = page.url();
  await page
    .locator(".nav")
    .getByRole("link", { name: "分拣作业", exact: true })
    .click();
  await page
    .locator(".nav")
    .getByRole("link", { name: "运行记录", exact: true })
    .click();
  check(
    "F26/F30 查询切区恢复",
    (await page.getByLabel("批次编号", { exact: true }).inputValue()) ===
      "20261105" && page.url().includes("search=20261105"),
  );
  await page.getByRole("button", { name: "查看", exact: true }).first().click();
  await page.locator(".batch-details .record-image .scene").waitFor();
  await shot(page, "demo-records-detail");
  const selected = page.url();
  const zoomButton = page
    .locator(".batch-details")
    .getByRole("button", { name: "放大", exact: true });
  await zoomButton.click();
  await page.locator("dialog[open] .scene").waitFor();
  await shot(page, "demo-image-expanded");
  await page.keyboard.press("Escape");
  check(
    "F18/F24/F34 放大退出恢复详情和焦点",
    (await page.locator(".batch-details").isVisible()) &&
      (await zoomButton.evaluate((e) => e === document.activeElement)) &&
      page.url() === selected,
  );
  await page.reload();
  await page.locator(".batch-details .scene").waitFor();
  check(
    "F24/T11 URL刷新恢复筛选与详情",
    (await page.getByLabel("批次编号", { exact: true }).inputValue()) ===
      "20261105" && page.url().includes("record="),
  );
  await page.getByRole("button", { name: "关闭批次详情" }).click();
  await page.goBack();
  await page.locator(".batch-details").waitFor();
  check("T11 前进后退恢复详情", page.url().includes("record="));
  await page.goForward();
  check("T11 前进关闭详情", !page.url().includes("record="));
  await page.getByLabel("开始日期").fill("2026-11-20");
  await page.getByLabel("结束日期").fill("2026-11-01");
  await page.getByText("开始日期不能晚于结束日期。").waitFor();
  check("F27 日期非法范围明确反馈");
  await page.goto(base + "/?demo=1&view=run");
  for (const width of [1440, 1280, 1024, 799, 768, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await page.waitForTimeout(80);
    check(
      `T13 ${width}px无整页横向溢出`,
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    );
    check(
      `T13 ${width}px主操作字号保持16px`,
      await page
        .locator(".task-control .control-main")
        .evaluate((e) => parseFloat(getComputedStyle(e).fontSize) >= 16),
    );
    await shot(page, `demo-running-${width}`);
  }
  await page.getByRole("button", { name: "展开主导航" }).click();
  check(
    "T13 窄屏完整导航可发现",
    await page
      .locator(".nav")
      .getByRole("link", { name: "运行记录", exact: true })
      .isVisible(),
  );
  await page
    .locator(".nav")
    .getByRole("link", { name: "运行记录", exact: true })
    .click();
  check("T13 导航后自动收起", !(await page.locator(".sidebar").isVisible()));
  await page.setViewportSize({ width: 720, height: 450 });
  await page.goto(base + "/?demo=1&view=run");
  await label(page, "Demo · 1440×900 屏幕的 200% CSS 视口等效检查");
  await shot(page, "demo-zoom-200-equivalent");
  check(
    "T13 200%等效视口无溢出",
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  );
  await page.emulateMedia({ reducedMotion: "reduce" });
  check(
    "F34 减少动态关闭阶段动画",
    await page
      .locator(".phase-indicator.waiting")
      .evaluate((e) => getComputedStyle(e).animationName === "none"),
  );
  const pairs = [
    ["body", "#17212b", "#f5f7f9"],
    ["secondary", "#526170", "#ffffff"],
    ["primary", "#ffffff", "#1769aa"],
    ["success", "#247a48", "#edf7f0"],
    ["warning", "#9a6200", "#fff7e8"],
    ["danger", "#b4232e", "#fdf0f1"],
    ["unknown", "#667480", "#ffffff"],
  ];
  const luminance = (hex) => {
    const rgb = hex
      .match(/[a-f\d]{2}/gi)
      .map((x) => parseInt(x, 16) / 255)
      .map((x) => (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4));
    return rgb[0] * 0.2126 + rgb[1] * 0.7152 + rgb[2] * 0.0722;
  };
  const contrast = pairs.map(([name, fg, bg]) => {
    const a = luminance(fg),
      b = luminance(bg);
    return {
      name,
      foreground: fg,
      background: bg,
      ratio: (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05),
    };
  });
  check(
    "T13 实际使用的七组文字Token对比度至少4.5:1",
    contrast.every((c) => c.ratio >= 4.5),
  );
  await writeFile(
    resolve(out, "contrast-results.json"),
    JSON.stringify(contrast, null, 2),
  );
  check("F33 Demo完全无API请求", demoApi === 0);
  await ctx.close();
  // HTTP fixtures exercise the unchanged gateway, credentials, mutations and real image decoder.
  ctx = await session();
  const p = await ctx.newPage();
  const f = {
    batch: null,
    owner: "",
    tokens: new Map(),
    issued: 0,
    claims: 0,
    releases: 0,
    heartbeats: [],
    controls: [],
    requestGets: 0,
    resolves: 0,
    hold: false,
    settle: false,
    imageMode: "ok",
    historyCalls: [],
    deferSnapshot: false,
    delayOriginal: false,
  };
  const readiness = {
    ready: true,
    checked_at: new Date().toISOString(),
    devices: ["camera", "inference", "arm", "calibration", "storage"].map(
      (id) => ({ id, ready: true, reason: "" }),
    ),
    placement_instructions: ["测试摆放要求：每色一块，不遮挡。"],
  };
  const all = [
    fixtures.running,
    fixtures.finished,
    fixtures.review,
    fixtures.stopped,
  ]
    .flatMap((b) => [b, structuredClone(b)])
    .map((b, i) => ({ ...structuredClone(b), batch_id: `test-history-${i}` }));
  function withImages(batch) {
    if (!batch) return null;
    batch = structuredClone(batch);
    batch.events = batch.events
      .filter(
        (e) =>
          e.scope !== "target" ||
          batch.targets.some((t) => t.target_id === e.target_id),
      )
      .map((e) => ({ ...e, batch_id: batch.batch_id }));
    if (batch.latest_scan) {
      for (const [kind, w, h] of [
        ["original", 8, 6],
        ["annotated", 10, 8],
      ])
        batch.latest_scan[kind] = {
          url: `/api/v1/images/${batch.latest_scan.scan_id}/${kind}`,
          width: w,
          height: h,
          image_space_id: kind === "original" ? "raw-test" : "rectified-test",
        };
    }
    return batch;
  }
  function role(sid) {
    return {
      session_id: sid,
      role: f.owner === sid ? "controller" : "reader",
      expires_at:
        f.owner === sid ? new Date(Date.now() + 60000).toISOString() : "",
      heartbeat_interval_ms: f.owner === sid ? 150 : 0,
    };
  }
  await ctx.route(base + "/api/v1/**", async (route) => {
    const req = route.request(),
      url = new URL(req.url()),
      path = url.pathname,
      method = req.method();
    const token = (req.headers()["authorization"] || "").replace("Bearer ", ""),
      sid = f.tokens.get(token) || "";
    const json = (data, status = 200) =>
      route.fulfill({
        status,
        contentType: "application/json",
        body: JSON.stringify(data),
      });
    if (path === "/api/v1/session") {
      if (token) return json({ session: role(sid) });
      const newSid = `test-page-${++f.issued}`,
        newToken = `test-token-${f.issued}`;
      f.tokens.set(newToken, newSid);
      return json({ session: role(newSid), page_token: newToken });
    }
    if (path === "/api/v1/session/claim") {
      f.claims++;
      if (f.owner && f.owner !== sid)
        return json({ accepted: false, reason: "owned" }, 409);
      f.owner = sid;
      return json({ accepted: true, reason: "" });
    }
    if (path === "/api/v1/session/release") {
      f.releases++;
      f.owner = "";
      return json({ accepted: true, reason: "" });
    }
    if (path === "/api/v1/snapshot")
      return json({
        batch: withImages(f.deferSnapshot ? null : f.batch),
        readiness,
        session: role(sid),
      });
    if (path === "/api/v1/heartbeat") {
      f.heartbeats.push(req.postDataJSON());
      return json({ accepted: true, reason: "" });
    }
    if (path === "/api/v1/batches") {
      f.historyCalls.push(Object.fromEntries(url.searchParams));
      let items = all.filter(
        (b) =>
          (!url.searchParams.get("search") ||
            b.batch_id.includes(url.searchParams.get("search"))) &&
          (!url.searchParams.get("state") ||
            b.state === url.searchParams.get("state")) &&
          (url.searchParams.get("anomaly") !== "true" ||
            b.has_anomaly ||
            b.targets.some((t) => ["failed", "unknown"].includes(t.state))),
      );
      const page = +url.searchParams.get("page") || 1,
        size = +url.searchParams.get("page_size") || 4;
      return json({
        items: items.slice((page - 1) * size, page * size).map(withImages),
        total: items.length,
        page,
        page_size: size,
      });
    }
    if (path === "/api/v1/batch") {
      const b =
        all.find((b) => b.batch_id === url.searchParams.get("batch_id")) ||
        f.batch;
      return b ? json(withImages(b)) : json({ reason: "not found" }, 404);
    }
    if (path === "/api/v1/control") {
      const body = req.postDataJSON();
      f.controls.push(body);
      assert.equal(body.session_id, sid);
      assert.ok(body.request_id);
      if (f.hold) return route.abort("failed");
      if (body.action === "start") {
        f.batch = structuredClone(fixtures.running);
        f.batch.batch_id = "test-live";
        f.batch.expected_colors = body.expected_colors;
        f.batch.targets = f.batch.targets
          .filter((t) => body.expected_colors.includes(t.color))
          .map((t) => ({ ...t, state: "pending" }));
      }
      if (body.action === "stop") f.batch.state = "stopping";
      if (body.action === "close_review") {
        f.batch.state = "stopped";
        f.batch.review_note = body.review_note;
      }
      return json({
        accepted: true,
        batch_id: f.batch.batch_id,
        state: f.batch.state,
        reason: "",
        request_id: body.request_id,
      });
    }
    if (path.startsWith("/api/v1/control-requests/")) {
      const body = f.controls.at(-1);
      assert.ok(path.includes(body.request_id));
      if (method === "GET") {
        f.requestGets++;
        return f.settle
          ? json({
              request_id: body.request_id,
              resolution: "not_found",
              result: null,
            })
          : json({ reason: "test pending" }, 503);
      }
      f.resolves++;
      assert.deepEqual(req.postDataJSON(), body);
      return json({
        request_id: body.request_id,
        resolution: "rejected",
        result: {
          request_id: body.request_id,
          accepted: false,
          batch_id: "",
          state: "",
          reason: "测试确认未受理，已阻止迟到提交",
        },
      });
    }
    if (path.startsWith("/api/v1/images/")) {
      if (f.imageMode === "missing") return json({ reason: "missing" }, 404);
      if (f.imageMode === "mime")
        return route.fulfill({ contentType: "text/html", body: "not image" });
      const original = path.endsWith("/original");
      if (original && f.delayOriginal)
        await new Promise((r) => setTimeout(r, 350));
      return route.fulfill({
        contentType: "image/png",
        body: png(
          f.imageMode === "dimensions" ? 1 : original ? 8 : 10,
          original ? 6 : 8,
        ),
      });
    }
    return json({ reason: "unhandled test endpoint" }, 404);
  });
  await p.goto(base + "/?view=run");
  await p
    .getByRole("button", { name: "申请控制权", exact: true })
    .first()
    .waitFor();
  await label(p, "隔离 HTTP 协议测试 · 无后端、无设备连接");
  await p.waitForTimeout(250);
  check(
    "F02/F05 初始只读且不发心跳",
    f.heartbeats.length === 0 && f.claims === 0,
  );
  await p
    .getByRole("button", { name: "申请控制权", exact: true })
    .first()
    .click();
  await until(() => f.heartbeats.length > 0);
  check("F03 显式申请后控制页面续租", f.claims === 1 && f.issued === 1);
  const issued = f.issued,
    claims = f.claims;
  await p
    .locator(".nav")
    .getByRole("link", { name: "运行记录", exact: true })
    .click();
  await p
    .locator(".nav")
    .getByRole("link", { name: "设备与视觉检查", exact: true })
    .click();
  await p
    .locator(".nav")
    .getByRole("link", { name: "分拣作业", exact: true })
    .click();
  check(
    "T03 切区不重复创建会话或申请",
    f.issued === issued && f.claims === claims,
  );
  await p.evaluate(() =>
    window.dispatchEvent(new PageTransitionEvent("pagehide")),
  );
  await p.waitForTimeout(100);
  const pausedHeartbeats = f.heartbeats.length;
  await p.waitForTimeout(400);
  check("F05 pagehide停止心跳与调度", f.heartbeats.length === pausedHeartbeats);
  await p.evaluate(() =>
    window.dispatchEvent(new PageTransitionEvent("pageshow")),
  );
  await until(() => f.heartbeats.length > pausedHeartbeats);
  check(
    "F05 pageshow恢复单实例且不重新claim",
    f.claims === 1 && f.issued === 1,
  );
  const second = await ctx.newPage();
  await second.goto(base + "/?view=records");
  await second.getByRole("button", { name: "申请控制权", exact: true }).click();
  await second.getByText("另一个标签页正在持有控制权。").first().waitFor();
  check("F05 多标签不重复占用控制锁", f.claims === 1);
  await second.close();
  readiness.ready = false;
  readiness.devices[0].ready = false;
  readiness.devices[0].reason = "隔离测试相机尚未就绪";
  await p.getByText("隔离测试相机尚未就绪", { exact: true }).waitFor();
  check(
    "F10/F11 就绪阻塞原因同屏并禁止启动",
    await p.getByRole("button", { name: "开始任务", exact: true }).isDisabled(),
  );
  readiness.ready = true;
  readiness.devices[0].ready = true;
  readiness.devices[0].reason = "";
  await until(() =>
    p.getByRole("button", { name: "开始任务", exact: true }).isEnabled(),
  );
  f.hold = true;
  await p.getByRole("button", { name: "开始任务", exact: true }).click();
  await p.getByText("控制结果待核对", { exact: true }).waitFor();
  await until(() => f.requestGets > 0);
  await shot(p, "isolated-http-uncertain");
  check(
    "F13 控制丢响应只核对原编号，不重发动作",
    f.controls.length === 1 && f.resolves === 0,
  );
  f.settle = true;
  await p.getByRole("button", { name: "重新查询", exact: true }).click();
  await until(() => f.resolves === 1);
  await until(() =>
    p.getByRole("button", { name: "开始任务", exact: true }).isEnabled(),
  );
  check("F13 not_found后携完整原请求收敛", f.controls.length === 1);
  f.hold = false;
  f.deferSnapshot = true;
  await p.getByRole("button", { name: "开始任务", exact: true }).click();
  await p.getByText("请求已接受", { exact: true }).waitFor();
  check(
    "F14 接受后等待权威快照，禁止重复启动",
    await p.getByRole("button", { name: "开始任务", exact: true }).isDisabled(),
  );
  await shot(p, "isolated-http-accepted");
  f.deferSnapshot = false;
  await p.locator(".scene").waitFor();
  check(
    "F11/F17 真实HTTP适配与PNG解码通过",
    f.controls.length === 2 && f.batch.batch_id === "test-live",
  );
  await p.getByRole("button", { name: "原图", exact: true }).click();
  await until(() =>
    p
      .locator(".scene")
      .getAttribute("width")
      .then((v) => v === "8"),
  );
  await p.getByText("图像信息", { exact: true }).click();
  check(
    "F19 原图独立空间",
    await p.getByText("raw-test", { exact: true }).isVisible(),
  );
  await p.getByRole("button", { name: "标注图", exact: true }).click();
  await until(() =>
    p
      .locator(".scene")
      .getAttribute("width")
      .then((v) => v === "10"),
  );
  check(
    "F19 标注图独立空间",
    await p.getByText("rectified-test", { exact: true }).isVisible(),
  );
  const controlsBeforePhaseInspect = f.controls.length;
  for (const label of ["观察", "识别", "定位", "执行"])
    await p
      .getByRole("button", {
        name: `${label}：查看阶段说明与记录`,
        exact: true,
      })
      .click();
  check(
    "真实模式阶段查看不发送控制命令",
    f.controls.length === controlsBeforePhaseInspect,
  );
  await p.getByRole("button", { name: "关闭阶段详情", exact: true }).click();
  f.delayOriginal = true;
  await p.getByRole("button", { name: "原图", exact: true }).click();
  await p.getByRole("button", { name: "标注图", exact: true }).click();
  await p.waitForTimeout(450);
  check(
    "F17 迟到原图不覆盖新选择",
    (await p.locator(".scene").getAttribute("width")) === "10",
  );
  f.delayOriginal = false;
  await p
    .locator(".task-control")
    .getByRole("button", { name: "停止批次", exact: true })
    .click();
  await p.getByRole("button", { name: "正在停止…", exact: true }).waitFor();
  check(
    "F12 停止保持stopping并无重复控制",
    f.controls.at(-1).action === "stop",
  );
  await shot(p, "isolated-http-stopping");
  f.batch = {
    ...structuredClone(fixtures.review),
    batch_id: "test-live-review",
  };
  await p
    .getByRole("button", { name: "现场检查后关闭", exact: true })
    .first()
    .waitFor();
  await p
    .getByRole("button", { name: "现场检查后关闭", exact: true })
    .first()
    .click();
  await p.getByLabel("处理说明", { exact: false }).fill("隔离测试现场核查说明");
  await p.getByLabel("已在现场检查并处理").check();
  f.batch = { ...f.batch, batch_id: "test-other-review" };
  await p.getByText("批次或状态已变化，原说明已保留，请重新核对。").waitFor();
  check(
    "F25 原批次变化阻止错误关闭",
    await p.getByRole("button", { name: "确认关闭批次" }).isDisabled(),
  );
  await p.getByRole("button", { name: "取消", exact: true }).click();
  await p
    .getByRole("button", { name: "现场检查后关闭", exact: true })
    .first()
    .click();
  await p.getByLabel("处理说明", { exact: false }).fill("隔离测试人工处理");
  await p.getByLabel("已在现场检查并处理").check();
  await p.getByRole("button", { name: "确认关闭批次" }).click();
  await until(() => f.batch.state === "stopped");
  check(
    "F25 人工关闭保留unknown",
    f.batch.targets.some((t) => t.state === "unknown") &&
      f.controls.at(-1).action === "close_review",
  );
  await p.getByRole("button", { name: "释放控制权", exact: true }).click();
  await until(() => f.releases === 1);
  check("F04 空闲显式释放控制权");
  await p
    .locator(".nav")
    .getByRole("link", { name: "运行记录", exact: true })
    .click();
  await p.getByRole("button", { name: "下一页", exact: true }).click();
  await until(() =>
    f.historyCalls.some((q) => q.page === "2" && q.page_size === "4"),
  );
  check("F30 服务端第二页与页码恢复", p.url().includes("page=2"));
  await p.getByLabel("批次编号", { exact: true }).fill("test-history-");
  await p.getByRole("button", { name: "仅看异常", exact: true }).click();
  await until(() =>
    f.historyCalls.some(
      (q) =>
        q.search === "test-history-" &&
        q.anomaly === "true" &&
        q.page_size === "4",
    ),
  );
  check("F26–F30 筛选和分页传给服务端");
  await p.goto(base + "/?view=records&record=test-history-0");
  await label(p, "隔离 HTTP 图像错误测试 · 无设备连接");
  await p.locator(".batch-details .scene").waitFor();
  for (const mode of ["mime", "dimensions", "missing"]) {
    f.imageMode = mode;
    await p
      .locator(".batch-details")
      .getByRole("button", { name: "原图", exact: true })
      .click();
    await p.locator(".batch-details .image-stage .error").waitFor();
    check(
      `F17 图像${mode}不借旧图`,
      (await p.locator(".batch-details .scene").count()) === 0,
    );
    f.imageMode = "ok";
    await p
      .locator(".batch-details")
      .getByRole("button", { name: "标注图", exact: true })
      .click();
    await p.locator(".batch-details .scene").waitFor();
  }
  await ctx.close();
  ctx = await session();
  const configPage = await ctx.newPage();
  await ctx.route(base + "/console-config.json", (route) =>
    route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        routes: null,
        pollIntervalMs: 1000,
        requestTimeoutMs: 6000,
      }),
    }),
  );
  await configPage.goto(base + "/?view=run");
  await configPage.getByText("连接不可用", { exact: true }).waitFor();
  check(
    "F01 缺配保持不可控制且不退Demo",
    (await configPage.locator(".preview-bar").count()) === 0 &&
      (await configPage
        .getByRole("button", { name: "开始任务", exact: true })
        .isDisabled()),
  );
  await ctx.close();
  check("浏览器无未处理页面异常", errors.length === 0);
  await writeFile(
    resolve(out, "browser-results.json"),
    JSON.stringify(
      {
        environment:
          "Demo + browser-routed isolated HTTP fixtures; no backend or hardware",
        checks,
        errors,
      },
      null,
      2,
    ),
  );
} catch (error) {
  await writeFile(
    resolve(out, "browser-failure.json"),
    JSON.stringify(
      { checks, errors, error: String(error), stack: error.stack },
      null,
      2,
    ),
  );
  for (const page of ctx?.pages() || [])
    await shot(page, "failure").catch(() => {});
  throw error;
} finally {
  await ctx?.close().catch(() => {});
  await browser.close();
  await new Promise((r) => server.close(r));
}
