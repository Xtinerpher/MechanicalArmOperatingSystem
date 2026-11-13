async (page) => {
  page.setDefaultTimeout(10000);
  const checks = [],
    errors = [];
  const check = (ok, label) => {
    if (!ok) throw new Error(label);
    checks.push(label);
  };
  page.on("pageerror", (e) => errors.push(e.message));
  const button = (name) => page.getByRole("button", { name, exact: true });
  const scenario = async (value) => {
    await page.getByLabel("切换演示场景").selectOption(value);
    if (value === "offline")
      await page.getByText("连接不可用", { exact: true }).waitFor();
    else
      await page.waitForFunction(
        () =>
          !document
            .querySelector(".notice")
            ?.textContent?.includes("连接不可用"),
      );
  };
  const close = () => button("关闭对话框").click();
  await page.goto("http://127.0.0.1:4173/?demo=1");
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.getByLabel("切换演示场景").selectOption("running");
  await page.setViewportSize({ width: 1440, height: 1020 });
  await button("停止批次").waitFor();
  const progress = page.getByRole("progressbar", { name: "目标处理进度" });
  check(
    (await progress.getAttribute("aria-valuenow")) === "2" &&
      (await progress.getAttribute("aria-valuemax")) === "4",
    "运行进度按已结束目标计为 2/4",
  );
  check(
    (await page.locator(".phase-steps li").allTextContents())
      .map((text) => text.trim())
      .join(",") === "观察,识别,定位,执行",
    "进度区域展示四个流程阶段",
  );
  check(
    (
      await page.locator('.phase-steps [aria-current="step"]').innerText()
    ).trim() === "执行",
    "运行阶段跟随当前批次快照",
  );
  check(
    await page
      .locator(".progress-fill")
      .evaluate(
        (el) =>
          Math.abs(
            el.getBoundingClientRect().width /
              el.parentElement.getBoundingClientRect().width -
              0.5,
          ) < 0.001,
      ),
    "进度条长度对应目标数量",
  );
  check(
    (await page.locator(".batch-line").innerText()).trim() === "20261105-004",
    "批次编号不带重复前缀",
  );
  check(
    !(await page.locator(".phase-bar").innerText()).includes("14:32:16") &&
      !(await page.locator(".phase-bar").innerText()).includes("采集于"),
    "画面底部不常驻采集时间",
  );
  check(
    (await page.locator(".assistant .target").count()) === 4,
    "全部预期目标保留",
  );
  check(
    !(await page.locator("main").innerText()).includes("最近确认"),
    "设备确认时间从主界面移入详情",
  );
  check((await button("放大").innerText()).trim() === "", "放大按钮仅图标");
  await button("设备已就绪").click();
  check(
    /预期数量\s*4 件/.test(await page.locator("dialog").innerText()),
    "设备详情显示件数",
  );
  check(
    (await page.locator("dialog").innerText()).includes(
      "红色、绿色、蓝色、黄色",
    ),
    "设备详情显示颜色",
  );
  check(
    (await page.locator("dialog").innerText()).includes("最近确认"),
    "设备详情显示确认时间",
  );
  await close();
  const recent = page.locator(".recent").filter({ hasText: "20261105-002" });
  check(
    await recent.locator(".status-line").evaluate((el) => {
      const [a, b] = el.children;
      const x = a.getBoundingClientRect(),
        y = b.getBoundingClientRect();
      return (
        x.height === y.height &&
        y.left >= x.right &&
        getComputedStyle(a).fontSize === getComputedStyle(b).fontSize
      );
    }),
    "异常和已停止标签同高同行同字号",
  );
  await recent.click();
  await page.locator("dialog .count-table").waitFor();
  check(
    (await page.locator("dialog h2").innerText()) === "20261105-002" &&
      !(await page.locator(".dialog-summary").innerText()).includes("开始于"),
    "最近批次详情的编号与时间不带重复提示",
  );
  check(
    (await page
      .locator("dialog")
      .getByRole("button", { name: "机械臂三维", exact: true })
      .count()) === 0,
    "最近批次详情没有三维入口",
  );
  await page
    .locator("dialog")
    .getByRole("button", { name: "原图", exact: true })
    .click();
  check(
    (await page.locator("dialog .scene rect[stroke]").count()) === 0,
    "历史图像仍可切换原图",
  );
  await page
    .locator("dialog")
    .getByRole("button", { name: "标注图", exact: true })
    .click();
  check(
    JSON.stringify(
      await page.locator("dialog .count-table td").allTextContents(),
    ) === JSON.stringify(["1", "0", "2", "1"]),
    "历史数量表准确并保留零值",
  );
  check(
    await page
      .locator("dialog .count-table td")
      .first()
      .evaluate((el) => parseFloat(getComputedStyle(el).fontSize) >= 22),
    "批次数量使用大字号",
  );
  await page.screenshot({
    path: "output/playwright/batch-detail.png",
    fullPage: true,
  });
  await close();
  await button("识别").click();
  check(
    (await page.locator(".detection-table tbody tr").count()) === 3,
    "全部候选保留同色和低置信度",
  );
  check(
    (await page.locator(".detection-table").innerText()).includes("0.41"),
    "候选置信度可查",
  );
  await button("原图").click();
  check(
    (await page.locator("main .scene rect[stroke]").count()) === 0,
    "原图切换移除检测框",
  );
  await button("标注图").click();
  check(
    (await page.locator("main .scene rect[stroke]").count()) === 3,
    "标注图恢复同次扫描检测框",
  );
  await button("放大").click();
  check(await page.locator("dialog").isVisible(), "放大打开");
  await close();
  await button("机械臂三维").click();
  check(await progress.isVisible(), "主界面三维模式仍显示处理进度");
  check(
    await page.getByText("暂无关节数据", { exact: true }).isVisible(),
    "三维保留且不伪造姿态",
  );
  await button("识别画面").click();
  await button("任务").click();
  check(
    (await page.locator(".image-info").getAttribute("open")) === null,
    "元数据默认收起",
  );
  await page.locator(".image-info summary").click();
  check(
    (await page.locator(".image-info").innerText()).includes("采集时间") &&
      (await page.locator(".image-info").innerText()).includes("14:32:16"),
    "采集时间保留在图像信息中",
  );
  check(
    (await page.locator(".image-info").innerText()).includes("demo-model-v1"),
    "展开元数据可查版本",
  );
  await page.locator(".image-info summary").click();
  await button("收起辅助信息").click();
  check(await progress.isVisible(), "收起辅助区仍显示处理进度");
  check(
    !(await page.locator(".assistant").count()) &&
      (await button("停止批次").isVisible()),
    "收起辅助区保留停止",
  );
  await button("展开辅助信息").click();
  await page.getByLabel("切换演示身份").selectOption("reader");
  await page.waitForFunction(
    () => document.querySelector(".session")?.textContent === "只读页面",
  );
  check(await button("停止批次").isDisabled(), "只读不能停止");
  check(await page.locator(".new-button").isDisabled(), "只读不能新建");
  await page.getByLabel("切换演示身份").selectOption("controller");
  await page.waitForFunction(
    () => document.querySelector(".session")?.textContent === "控制页面",
  );
  await scenario("ready");
  await button("启动批次").waitFor();
  check((await progress.count()) === 0, "准备页不显示上一批进度");
  for (const value of ["red", "green", "blue", "yellow"])
    await page.locator(`input[value="${value}"]`).uncheck();
  check(await button("启动批次").isDisabled(), "无颜色禁止启动");
  await page.locator('input[value="red"]').check();
  await page.locator('input[value="yellow"]').check();
  await button("设备已就绪").click();
  check(
    /预期数量\s*2 件/.test(await page.locator("dialog").innerText()) &&
      (await page.locator("dialog").innerText()).includes("尚未启动"),
    "准备详情跟随选择",
  );
  await close();
  await button("启动批次").click();
  await page.getByText("等待首次识别画面", { exact: true }).waitFor();
  check(
    (await progress.getAttribute("aria-valuenow")) === "0" &&
      (await progress.getAttribute("aria-valuemax")) === "2",
    "新批次按实际目标数从零开始",
  );
  check(
    (await page.locator(".assistant .target").count()) === 2,
    "新批次仅选择的两目标",
  );
  check(
    (await page.locator(".assistant .count-table td").first().innerText()) ===
      "0",
    "新批次不沿用完成数",
  );
  check(await button("放大").isDisabled(), "新批次不沿用旧图");
  await page.locator(".new-button").click();
  check(
    (await page.locator(".notice").innerText()).includes("尚未结束"),
    "运行中不能重入批次",
  );
  await scenario("running");
  check(await page.evaluate(async () => {
    const positions = [];
    for (let i = 0; i < 10; i++) {
      await new Promise(requestAnimationFrame);
      positions.push(document.querySelector(".page-head button").getBoundingClientRect().x);
    }
    return Math.max(...positions) - Math.min(...positions) < 0.1;
  }), "临界溢出和等待动画不引发页面缩放抖动");
  await button("停止批次").click();
  await page
    .getByText("等待当前动作结束，已禁止新目标。", { exact: false })
    .waitFor();
  check(await button("正在停止…").isDisabled(), "停止呈现等待服务端终态");
  await scenario("offline");
  check(
    await page.getByText("此前画面", { exact: true }).isVisible(),
    "断线保留旧图标识",
  );
  check(await page.locator(".page-head button").isDisabled(), "断线禁用控制");
  check(
    await page
      .locator(".batch-progress")
      .evaluate((el) => el.getAnimations({ subtree: true }).length === 0),
    "断线停止阶段等待和推进动画",
  );
  check(
    (await progress.getAttribute("aria-valuetext")).includes("此前进度") &&
      (await progress.getAttribute("aria-valuenow")) === "2",
    "断线保留此前进度并标明过期",
  );
  await scenario("review");
  check(
    (await page.locator('.phase-steps [aria-current="step"]').count()) === 0 &&
      (await page
        .locator(".batch-progress")
        .evaluate((el) => el.getAnimations({ subtree: true }).length === 0)),
    "人工确认状态不显示进行中阶段或动画",
  );
  check(
    (await progress.getAttribute("aria-valuenow")) === "2" &&
      (await progress.getAttribute("aria-valuetext")).includes("1 个待核对"),
    "未知结果不推进进度且保留可访问的待核对说明",
  );
  await button("检查后关闭批次").click();
  await page.getByLabel("已在现场检查并处理").check();
  await page.locator("#review-note").fill("   ");
  await button("确认关闭批次").click();
  check(
    (await page.locator("dialog").innerText()).includes("处理说明不能为空"),
    "异常关闭拒绝空白说明",
  );
  await page.locator("#review-note").fill("已现场确认并停止，保留未知结果。");
  await button("确认关闭批次").click();
  await page.waitForFunction(() => !document.querySelector("dialog")?.open);
  check(
    (await progress.getAttribute("aria-valuenow")) === "3" &&
      (await page
        .locator(".progress-fill")
        .evaluate(
          (el) =>
            Math.abs(
              el.getBoundingClientRect().width /
                el.parentElement.getBoundingClientRect().width -
                0.75,
            ) < 0.001,
        )),
    "异常关闭保留实际进度而非强行填满",
  );
  check(
    (await page.locator(".assistant .target-state.unknown").count()) === 1,
    "关闭保留未知结果",
  );
  check(
    (await page.locator(".recent").first().innerText()).includes("异常"),
    "关闭后异常标签保留",
  );
  await button("历史记录").click();
  await page.locator(".history-table tbody tr").first().waitFor();
  check((await progress.count()) === 0, "历史记录页面不展示实时进度");
  await button("仅看异常").click();
  await page.waitForFunction(
    () =>
      document.querySelectorAll(".history-table .status-badge-danger")
        .length === 3,
  );
  check(
    (await page.locator(".history-table tbody tr").count()) === 3,
    "异常筛选包含已关闭和历史异常",
  );
  await button("仅看异常").click();
  await page.getByLabel("批次编号", { exact: true }).fill("20261105-003");
  await page.waitForFunction(
    () =>
      document.querySelectorAll(".history-table tbody tr").length === 1 &&
      document
        .querySelector(".history-table")
        ?.textContent?.includes("20261105-003"),
  );
  check(
    (await page.locator(".history-table tbody tr").count()) === 1,
    "历史编号查找",
  );
  await button("查看").click();
  await page.locator("dialog .count-table").waitFor();
  check(
    (await page
      .locator("dialog")
      .getByRole("button", { name: "机械臂三维", exact: true })
      .count()) === 0 &&
      (await page.locator("dialog h2").innerText()) === "20261105-003",
    "历史查询详情同样移除三维与编号前缀",
  );
  await page
    .locator("dialog .target")
    .filter({ hasText: "黄色" })
    .locator("summary")
    .click();
  check(
    (await page.locator("dialog").innerText()).includes(
      "专门复查 1 次后仍未可靠检出",
    ),
    "历史原因独立于当前场景",
  );
  await close();
  await page.getByLabel("批次编号", { exact: true }).fill("");
  await page.getByLabel("开始日期").fill("2026-11-04");
  await page.getByLabel("结束日期").fill("2026-11-04");
  await page.waitForFunction(
    () => document.querySelectorAll(".history-table tbody tr").length === 4,
  );
  check(
    (await page.locator(".history-table").innerText()).includes("20261104"),
    "历史日期过滤",
  );
  await page.getByLabel("开始日期").fill("2026-11-05");
  await page
    .getByText("开始日期不能晚于结束日期。", { exact: false })
    .waitFor();
  check(await page.locator(".error").isVisible(), "无效日期范围提示");
  await page.getByLabel("开始日期").fill("");
  await page.getByLabel("结束日期").fill("");
  await page.waitForFunction(() => !document.querySelector(".error"));
  await button("下一页").click();
  check(
    (await page.locator(".pagination").innerText()).includes("2 / 2"),
    "历史分页",
  );
  await scenario("running");
  await scenario("finished");
  check(
    (await page.locator('.phase-steps [aria-current="step"]').count()) === 0 &&
      (await page
        .locator(".batch-progress")
        .evaluate((el) => el.getAnimations({ subtree: true }).length === 0)),
    "终态不保留进行中阶段或等待动画",
  );
  check(
    (await progress.getAttribute("aria-valuenow")) === "4" &&
      (await page.locator(".assistant .count-table td").allTextContents()).join(
        ",",
      ) === "3,0,1,0",
    "跳过计入结束进度但仍区别于动作完成",
  );
  await scenario("running");
  for (const width of [1920, 1440, 1024, 768, 390, 320]) {
    await page.setViewportSize({ width, height: 1020 });
    await page.waitForFunction(
      () =>
        Math.abs(
          document.querySelector(".app").getBoundingClientRect().width -
            document.documentElement.getBoundingClientRect().width,
        ) < 2,
    );
    check(
      await page.evaluate(
        () =>
          document.documentElement.scrollWidth <=
          document.documentElement.clientWidth,
      ),
      `${width}px 主页面无横向溢出`,
    );
    check(
      await page.evaluate(() => {
        const shell = document.querySelector(".shell").getBoundingClientRect(),
          side = document.querySelector(".sidebar").getBoundingClientRect();
        const visual = document
            .querySelector("main .visual")
            .getBoundingClientRect(),
          assistant = document
            .querySelector(".assistant")
            .getBoundingClientRect();
        return (
          Math.abs(side.width / shell.width - 190 / 1440) < 0.002 &&
          assistant.left > visual.left &&
          Math.abs(assistant.top - visual.top) < 2
        );
      }),
      `${width}px 窗口保持侧栏和主辅布局比例`,
    );
    check(
      await page.locator(".batch-progress").evaluate((el) => {
        const rect = el.getBoundingClientRect();
        const workspace = document
          .querySelector(".workspace")
          .getBoundingClientRect();
        const scale =
          document.documentElement.getBoundingClientRect().width / 1440;
        return (
          Math.abs(rect.width - workspace.width) < 1 &&
          rect.bottom <= workspace.top &&
          Math.abs(
            el.querySelector(".progress-track").getBoundingClientRect().height -
              4 * scale,
          ) < 0.1
        );
      }),
      `${width}px 进度条保持位置与缩放比例`,
    );
    await page.screenshot({
      path: `output/playwright/monitor-${width}.png`,
      fullPage: true,
    });
    await button("设备已就绪").click();
    check(
      await page.locator("dialog").evaluate((el) => {
        const rect = el.getBoundingClientRect();
        const scale =
          document.documentElement.getBoundingClientRect().width / 1440;
        return (
          Math.abs(rect.width - 650 * scale) < 2 &&
          Math.abs(
            (rect.left + rect.right) / 2 -
              document.documentElement.getBoundingClientRect().width / 2,
          ) < 2 &&
          rect.top >= 0 &&
          rect.bottom <= innerHeight + 1
        );
      }),
      `${width}px 弹窗等比缩放且居中`,
    );
    if (width === 1024)
      await page.screenshot({
        path: "output/playwright/devices-1024.png",
        fullPage: true,
      });
    await close();
  }
  await page.setViewportSize({ width: 1440, height: 1020 });
  check(errors.length === 0, "浏览器无脚本异常");
  return {
    passed: checks.length,
    checks,
    errors,
    scope: "实际生产构建的本地演示，不含真实后端或设备",
  };
}
