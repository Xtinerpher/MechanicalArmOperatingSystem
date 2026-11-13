async (page) => {
  page.setDefaultTimeout(10000);
  await page.unrouteAll({ behavior: "wait" });
  await page.emulateMedia({ reducedMotion: "no-preference" });
  const checks = [],
    errors = [];
  const check = (ok, label) => {
    if (!ok) throw new Error(label);
    checks.push(label);
  };
  page.on("pageerror", (e) => errors.push(e.message));
  const origin = "http://127.0.0.1:4173";
  await page.goto(origin + "/");
  await page.evaluate(() => {
    sessionStorage.removeItem("sorting-control-session");
    sessionStorage.removeItem("sorting-pending-control");
  });
  await page
    .getByText("服务接口尚未配置，设备状态待确认。", { exact: false })
    .waitFor();
  check(
    await page
      .getByRole("button", { name: "启动批次", exact: true })
      .isDisabled(),
    "未配置真实接口默认禁止控制",
  );
  check(
    !(await page.locator(".preview-bar").count()),
    "真实模式不自动回退演示",
  );
  let role = "reader",
    controls = 0,
    heartbeats = 0,
    behavior = "accept";
  let imageBehavior = "html";
  const png = Buffer.from(
    await page.evaluate(() => {
      const canvas = document.createElement("canvas");
      canvas.width = 2;
      canvas.height = 1;
      canvas.getContext("2d").fillRect(0, 0, 2, 1);
      return canvas.toDataURL("image/png").split(",")[1];
    }),
    "base64",
  );
  const time = "2026-11-05T14:32:18+08:00";
  const makeBatch = () => ({
    batch_id: "fixture-batch",
    state: "running",
    expected_colors: ["red"],
    started_at: time,
    updated_at: time,
    phase: "observing",
    action_detail: "等待姿态确认",
    reason: "",
    review_note: "",
    has_anomaly: false,
    targets: [
      {
        target_id: "fixture-target",
        color: "red",
        state: "pending",
        reason: "",
        scan_id: null,
        command_id: null,
        recheck_count: 0,
      },
    ],
    events: [],
    latest_scan: null,
  });
  let batch = makeBatch();
  const readiness = {
    ready: true,
    checked_at: time,
    devices: ["camera", "inference", "arm", "calibration", "storage"].map(
      (id) => ({ id, ready: true, reason: "" }),
    ),
    placement_instructions: ["现场验证的有效工作区。"],
  };
  const routes = Object.fromEntries(
    ["snapshot", "history", "batch", "control", "heartbeat"].map((key) => [
      key,
      origin + "/fixture/" + key,
    ]),
  );
  await page.route("**/console-config.json", (route) =>
    route.fulfill({
      json: { routes, requestTimeoutMs: 150, pollIntervalMs: 120 },
    }),
  );
  const serve = async (route) => {
    const key = new URL(route.request().url()).pathname.split("/").pop();
    if (key === "snapshot")
      return route.fulfill({
        json: {
          batch,
          readiness,
          session: {
            session_id: "fixture-session",
            role,
            expires_at: new Date(Date.now() + 60000).toISOString(),
            heartbeat_interval_ms: 80,
          },
        },
      });
    if (key === "history")
      return route.fulfill({
        json: {
          items: batch ? [batch] : [],
          total: batch ? 1 : 0,
          page: 1,
          page_size: 3,
        },
      });
    if (key === "batch") return route.fulfill({ json: batch });
    if (key === "heartbeat") {
      heartbeats++;
      return route.fulfill({
        json: {
          accepted: role === "controller",
          reason: role === "controller" ? "" : "只读页面",
        },
      });
    }
    if (key.startsWith("image") && imageBehavior !== "html") {
      if (key === "image-late")
        await new Promise((resolve) => setTimeout(resolve, 400));
      try {
        return await route.fulfill({ contentType: "image/png", body: png });
      } catch {
        return;
      }
    }
    if (key === "image")
      return route.fulfill({
        contentType: "text/html",
        body: "<html>not an image</html>",
      });
    if (key === "control") {
      controls++;
      const request = route.request().postDataJSON();
      if (behavior === "deny")
        return route.fulfill({
          json: {
            accepted: false,
            batch_id: "",
            state: "",
            reason: "存储尚未就绪",
          },
        });
      if (request.action === "start") batch = makeBatch();
      if (request.action === "stop") batch = { ...batch, state: "stopping" };
      if (behavior === "timeout") {
        await new Promise((resolve) => setTimeout(resolve, 400));
        try {
          await route.fulfill({
            json: {
              accepted: true,
              batch_id: batch.batch_id,
              state: batch.state,
              reason: "",
            },
          });
        } catch {}
        return;
      }
      return route.fulfill({
        json: {
          accepted: true,
          batch_id: batch.batch_id,
          state: batch.state,
          reason: "",
        },
      });
    }
    return route.fulfill({ status: 404, json: { reason: "not found" } });
  };
  await page.route("**/fixture/**", serve);
  await page.reload();
  await page.getByRole("button", { name: "停止批次", exact: true }).waitFor();
  check(
    await page
      .getByRole("button", { name: "停止批次", exact: true })
      .isDisabled(),
    "服务端只读身份禁止控制",
  );
  await page.waitForTimeout(400);
  check(heartbeats === 0, "只读页面不发送浏览器心跳");
  role = "controller";
  await page.waitForFunction(
    () => !document.querySelector(".page-head button")?.disabled,
  );
  await page.waitForTimeout(250);
  check(heartbeats > 0, "已确认控制页面发送真实浏览器心跳");
  const reader = await page.context().newPage();
  await reader.route("**/console-config.json", (route) =>
    route.fulfill({
      json: { routes, requestTimeoutMs: 150, pollIntervalMs: 120 },
    }),
  );
  let secondHeartbeats = 0;
  await reader.route("**/fixture/**", async (route) => {
    if (route.request().url().endsWith("/heartbeat")) secondHeartbeats++;
    return serve(route);
  });
  await reader.goto(origin + "/");
  await reader.getByRole("button", { name: "停止批次", exact: true }).waitFor();
  check(
    await reader
      .getByRole("button", { name: "停止批次", exact: true })
      .isDisabled(),
    "第二标签即使收到控制身份也不能共同操作",
  );
  await reader.waitForTimeout(250);
  check(secondHeartbeats === 0, "第二标签不代发心跳");
  await reader.close();
  const currentPhase = page.locator('.phase-steps [aria-current="step"]');
  check(
    (await currentPhase.innerText()).trim() === "观察",
    "HTTP 初始阶段显示观察",
  );
  const rotationBefore = await page
    .locator(".phase-indicator.waiting")
    .evaluate((el) => el.getAnimations()[0].currentTime);
  await page.waitForTimeout(100);
  check(
    (await page
      .locator(".phase-indicator.waiting")
      .evaluate((el) => el.getAnimations()[0].currentTime)) > rotationBefore,
    "当前阶段等待动画真实运行",
  );
  const labels = {
    recognizing: "识别",
    locating: "定位",
    executing: "执行",
    observing: "观察",
  };
  for (const phase of ["recognizing", "locating", "executing", "observing"]) {
    batch.phase = phase;
    await page.waitForFunction(
      (label) =>
        document
          .querySelector('.phase-steps [aria-current="step"]')
          ?.textContent.trim() === label,
      labels[phase],
    );
    await page.waitForTimeout(70);
    check(
      await page
        .locator(".phase-highlight")
        .evaluate((el) =>
          el
            .getAnimations()
            .some((animation) => animation.playState === "running"),
        ),
      `${labels[phase]}阶段高亮按服务端状态平滑推进`,
    );
    await page.waitForTimeout(220);
  }
  check(
    (await page.getByRole("progressbar").getAttribute("aria-valuenow")) === "0",
    "阶段循环和等待不会增加整批已结束数量",
  );
  batch.phase = null;
  await page.getByText("阶段待确认", { exact: true }).waitFor();
  check(
    (await currentPhase.count()) === 0 &&
      (await page.locator(".phase-indicator.waiting").count()) === 0,
    "缺少阶段时不推测阶段或播放等待动画",
  );
  batch.phase = "observing";
  await currentPhase.waitFor();
  await page.emulateMedia({ reducedMotion: "reduce" });
  check(
    await page
      .locator(".batch-progress")
      .evaluate((el) => el.getAnimations({ subtree: true }).length === 0),
    "减少动态效果设置关闭等待和推进动画",
  );
  batch.phase = "executing";
  await page.waitForFunction(
    () =>
      document
        .querySelector('.phase-steps [aria-current="step"]')
        ?.textContent.trim() === "执行",
  );
  check(
    await page
      .locator(".phase-highlight")
      .evaluate((el) => getComputedStyle(el).transitionDuration === "0s"),
    "减少动态效果时阶段仍更新且无过渡",
  );
  await page.screenshot({
    path: "output/playwright/phase-executing.png",
    fullPage: true,
  });
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.getByRole("button", { name: "停止批次", exact: true }).click();
  await page.getByRole("button", { name: "正在停止…", exact: true }).waitFor();
  check(controls === 1, "一次停止点击只发送一次请求");
  check(
    (await page
      .locator(".batch-progress")
      .evaluate((el) => el.getAnimations({ subtree: true }).length === 0)) &&
      (await currentPhase.innerText()).trim() === "执行",
    "停止中静态保留明确阶段并关闭动画",
  );
  batch = null;
  await page.waitForFunction(
    () => document.querySelector("h1")?.textContent === "准备批次",
  );
  behavior = "deny";
  await page.getByRole("button", { name: "启动批次", exact: true }).click();
  await page.getByText("存储尚未就绪", { exact: false }).waitFor();
  check(batch === null, "服务端拒绝不会在前端创建批次");
  behavior = "timeout";
  await page.getByRole("button", { name: "启动批次", exact: true }).click();
  await page.getByText("控制结果待核对", { exact: true }).waitFor();
  const sent = controls;
  await page.waitForTimeout(500);
  check(controls === sent, "控制超时和迟到响应不自动重发");
  check(
    await page.locator(".page-head button").isDisabled(),
    "超时后即使查询到运行批次也保持控制锁定",
  );
  await page.reload();
  await page.getByText("控制结果待核对", { exact: true }).waitFor();
  check(
    controls === sent && (await page.locator(".page-head button").isDisabled()),
    "刷新保留待核对结果且不重放请求",
  );
  await page.evaluate(() =>
    sessionStorage.removeItem("sorting-pending-control"),
  );
  batch = makeBatch();
  batch.latest_scan = {
    scan_id: "fixture-scan",
    captured_at: time,
    status: "OK",
    reason: "",
    model_version: "fixture-model",
    calibration_version: null,
    detections: [],
    original: {
      url: origin + "/fixture/image",
      width: 800,
      height: 600,
      image_space_id: "camera",
    },
    annotated: {
      url: origin + "/fixture/image",
      width: 800,
      height: 600,
      image_space_id: "camera",
    },
  };
  await page.reload();
  await page
    .getByText("图片不可用，或服务返回了错误内容。", { exact: true })
    .waitFor();
  check(
    await page.getByRole("button", { name: "放大", exact: true }).isDisabled(),
    "图片错误回退 HTML 时明确报错且不放大旧图",
  );
  check(
    !(await page.locator(".scene").count()),
    "图片响应失败不展示另一扫描或示例图",
  );
  imageBehavior = "png";
  batch.latest_scan.original = {
    ...batch.latest_scan.original,
    width: 2,
    height: 1,
  };
  batch.latest_scan.annotated = {
    ...batch.latest_scan.annotated,
    width: 2,
    height: 1,
  };
  await page.reload();
  await page.locator("main img.scene").waitFor();
  check(
    await page
      .locator("main img.scene")
      .evaluate((img) => img.naturalWidth === 2 && img.naturalHeight === 1),
    "实际 PNG 经读取和解码后显示正确尺寸",
  );
  await page.getByRole("button", { name: "原图", exact: true }).click();
  await page.locator("main img.scene").waitFor();
  check(
    (await page.locator("main img.scene").getAttribute("alt")).includes(
      "原图，扫描 fixture-scan",
    ),
    "HTTP 图片切换保留同次扫描编号",
  );
  await page.getByRole("button", { name: "放大", exact: true }).click();
  await page.locator("dialog img.scene").waitFor();
  check(
    await page.locator("dialog img.scene").isVisible(),
    "HTTP 图片可独立读取并放大",
  );
  await page.getByRole("button", { name: "关闭对话框", exact: true }).click();
  const lateRequest = page.waitForRequest("**/image-late");
  batch.latest_scan = {
    ...batch.latest_scan,
    scan_id: "fixture-late",
    original: {
      ...batch.latest_scan.original,
      url: origin + "/fixture/image-late",
    },
  };
  await lateRequest;
  batch.latest_scan = {
    ...batch.latest_scan,
    scan_id: "fixture-current",
    original: {
      ...batch.latest_scan.original,
      url: origin + "/fixture/image-current",
    },
  };
  await page
    .getByRole("img", { name: "原图，扫描 fixture-current", exact: true })
    .waitFor();
  await page.waitForTimeout(450);
  check(
    (await page.locator("main img.scene").getAttribute("alt")).endsWith(
      "fixture-current",
    ),
    "迟到旧图不能覆盖新扫描",
  );
  batch.targets[0].state = "failed";
  await page.waitForFunction(
    () =>
      document
        .querySelector('[role="progressbar"]')
        ?.getAttribute("aria-valuenow") === "1",
  );
  check(
    (await page.locator(".assistant .count-table td").allTextContents()).join(
      ",",
    ) === "0,1,0,0",
    "服务端失败结果计入结束进度但不冒充动作完成",
  );
  batch.targets[0].state = "unknown";
  await page.waitForFunction(
    () =>
      document
        .querySelector('[role="progressbar"]')
        ?.getAttribute("aria-valuenow") === "0",
  );
  check(
    (await page.getByRole("progressbar").getAttribute("aria-valuetext")).includes("1 个待核对"),
    "进度随最新服务端结果更正而非只增不减",
  );
  await page.waitForTimeout(300);
  check(
    (await page.getByRole("progressbar").getAttribute("aria-valuenow")) === "0",
    "等待与轮询不会自行推进进度",
  );
  check(errors.length === 0, "HTTP 适配浏览器检查无脚本异常");
  await page.unrouteAll({ behavior: "wait" });
  await page.goto(origin + "/?demo=1");
  return {
    passed: checks.length,
    checks,
    controls,
    heartbeats,
    errors,
    scope: "真实构建页面与浏览器拦截 HTTP，未运行 FastAPI、ROS 或设备",
  };
}
