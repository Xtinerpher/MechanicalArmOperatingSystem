async (page) => {
  // Run only against sorting_software with a new temporary database.
  // The POST reaches real FastAPI; only its response is deliberately lost.
  const checks = [];
  function check(name, condition) {
    checks.push({ name, passed: !!condition });
    if (!condition) throw new Error(name);
  }
  const claim = page.getByRole("button", { name: "申请控制权", exact: true }).first();
  if (await claim.isVisible()) await claim.click();
  await page
    .getByRole("button", { name: "新建批次", exact: true })
    .first()
    .click();
  await page.getByRole("button", { name: "启动批次", exact: true }).waitFor();
  const pendingKey = "sorting-pending-control";
  let controlPosts = 0,
    queries = 0,
    acceptedBatch = "";
  const requests = (request) => {
    const url = new URL(request.url());
    if (url.pathname === "/api/v1/control" && request.method() === "POST")
      controlPosts++;
    if (
      url.pathname.startsWith("/api/v1/control-requests/") &&
      request.method() === "GET"
    )
      queries++;
  };
  page.on("request", requests);
  await page.route(
    "**/api/v1/control",
    async (route) => {
      const response = await route.fetch({ maxRetries: 0 });
      const data = await response.json();
      check(
        "real backend accepted original request",
        response.ok() && data.accepted,
      );
      acceptedBatch = data.batch_id;
      await route.abort("failed");
    },
    { times: 1 },
  );
  await page.getByRole("button", { name: "启动批次", exact: true }).click();
  await page.waitForFunction(
    (key) => sessionStorage.getItem(key) === null,
    pendingKey,
    { timeout: 12000 },
  );
  await page.waitForFunction(
    (batchId) =>
      document.body.innerText.includes(batchId) &&
      document.querySelector(".target-panel .count-table tbody td")?.textContent.trim() === "4",
    acceptedBatch,
    { timeout: 20000 },
  );
  check("lost response reconciled by original request id", queries >= 1);
  check("exactly one control POST, no repeated start", controlPosts === 1);
  check(
    "page shows authoritative batch id",
    (await page.locator("body").innerText()).includes(acceptedBatch),
  );
  const annotated = page.getByRole("img", { name: /^标注图，扫描/ });
  await annotated.waitFor();
  check(
    "annotated PNG decoded",
    await annotated.evaluate(
      (image) => image.complete && image.naturalWidth === 640,
    ),
  );
  await page.getByRole("button", { name: "原图", exact: true }).click();
  const original = page.getByRole("img", { name: /^原图，扫描/ });
  await original.waitFor();
  check(
    "original PNG decoded",
    await original.evaluate(
      (image) => image.complete && image.naturalWidth === 640,
    ),
  );
  await page.getByRole("link", { name: "运行记录", exact: true }).click();
  await page.waitForFunction(
    (batchId) => document.querySelector("table")?.innerText.includes(batchId),
    acceptedBatch,
  );
  check("history reads persisted batch", true);
  page.off("request", requests);
  const report = {
    boundary:
      "real Vue/FastAPI/SQLite/coordinator; synthetic pixels/predictions/IK/readback",
    batch_id: acceptedBatch,
    control_posts: controlPosts,
    request_queries: queries,
    checks,
  };
  await page.evaluate((report) => {
    window.__integrationReport = report;
  }, report);
  await page.screenshot({ path: "output/playwright/integration-history.png" });
  return report;
}
