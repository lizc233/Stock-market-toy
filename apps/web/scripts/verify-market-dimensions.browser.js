async (page) => {
  const failures = [];
  const checks = [];
  const pageErrors = [];
  const submissions = [];
  page.on("pageerror", error => pageErrors.push(error.message));
  page.on("request", request => { if (request.method() === "POST" && request.url().includes("/api/research/analysis/runs")) submissions.push(request.url()); });
  const panel = page.getByTestId("market-dimensions");
  const runButton = panel.getByRole("button", { name: "运行NDX分析", exact: true });
  const record = async (name, action) => {
    try { await action(); checks.push(name); }
    catch (error) { failures.push({ name, message: error.message }); }
  };
  const assert = (condition, message) => { if (!condition) throw new Error(message); };
  const mock = (status, detail) => ({ status, contentType: "application/json", body: JSON.stringify({ detail }) });
  await page.setViewportSize({ width: 1280, height: 960 });
  await page.goto("http://127.0.0.1:3000/research#all");
  await runButton.waitFor({ state: "visible" });
  await page.waitForFunction(() => !document.querySelector('[data-testid="market-dimensions"] button')?.disabled);
  await record("initial load does not start analysis", async () => assert(submissions.length === 0, "Unexpected initial POST"));
  await record("real analysis and formula detail", async () => {
    await runButton.click();
    await panel.getByText(/数据日期/).waitFor();
    assert(!(await panel.getByRole("alert").count()), "Real analysis failed");
    assert((await panel.innerText()).includes("联合判断不完整"), "Missing incomplete breadth explanation");
    await panel.getByText("展开原始指标与公式 · Trend", { exact: true }).click();
    await panel.getByRole("button", { name: "查看指标与证据 · Risk", exact: true }).click();
    await panel.getByText("展开原始指标与公式 · Risk", { exact: true }).click();
    assert((await panel.innerText()).includes("Wilder"), "Missing indicator method");
    await panel.screenshot({ path: "output/playwright/b4-desktop.png" });
  });
  const latest = await (await page.request.get("http://127.0.0.1:8420/api/research/analysis/latest")).json();
  await record("real fixed archive", async () => {
    await panel.getByRole("textbox", { name: "分析快照ID" }).fill(latest.analysis_id);
    await panel.getByRole("button", { name: "查看分析归档", exact: true }).click();
    await panel.getByText("固定历史分析与输入批次，不能当作当前实时行情", { exact: true }).waitFor();
  });
  await record("390px layout", async () => {
    await page.setViewportSize({ width: 390, height: 844 });
    await panel.scrollIntoViewIfNeeded();
    const widths = await page.evaluate(() => ({ viewport: innerWidth, document: document.documentElement.scrollWidth }));
    assert(widths.document === widths.viewport, JSON.stringify(widths));
    await panel.screenshot({ path: "output/playwright/b4-mobile.png" });
  });
  const runs = "**/api/research/analysis/runs";
  const archives = "**/api/research/analysis/snapshots/*";
  await record("database unavailable clears previous success", async () => {
    await page.route(runs, route => route.fulfill(mock(503, { code: "analysis_not_ready", message: "测试：数据库不可用" })));
    await runButton.click();
    await panel.getByRole("alert").filter({ hasText: "测试：数据库不可用" }).waitFor();
    assert(!(await panel.getByText(/数据日期/).count()), "Old success still displayed");
    await page.unroute(runs);
  });
  await record("source unavailable in task status", async () => {
    const runId = "a".repeat(8) + "-" + "b".repeat(32);
    const progress = `**/api/research/analysis/runs/${runId}`;
    await page.route(runs, route => route.fulfill({ status: 202, contentType: "application/json", body: JSON.stringify({ run_id: runId, status: "queued" }) }));
    await page.route(progress, route => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ run_id: runId, status: "failed", stage: "index_history", error: { code: "history_unavailable", message: "测试：数据源暂不可用", attempts: [{ source: "sina", status: "failed" }] } }) }));
    await runButton.click();
    await panel.getByRole("alert").filter({ hasText: "测试：数据源暂不可用" }).waitFor();
    await page.unroute(runs); await page.unroute(progress);
  });
  await record("archive not found", async () => {
    await page.route(archives, route => route.fulfill(mock(404, { code: "analysis_not_found", message: "测试：历史批次不存在" })));
    await panel.getByRole("button", { name: "查看分析归档", exact: true }).click();
    await panel.getByRole("alert").filter({ hasText: "测试：历史批次不存在" }).waitFor();
    await page.unroute(archives);
  });
  await record("archive integrity failure", async () => {
    await page.route(archives, route => route.fulfill(mock(503, { code: "analysis_archive_unavailable", message: "测试：归档完整性校验失败" })));
    await panel.getByRole("button", { name: "查看分析归档", exact: true }).click();
    await panel.getByRole("alert").filter({ hasText: "测试：归档完整性校验失败" }).waitFor();
    await page.unroute(archives);
  });
  await record("network disconnected", async () => {
    await page.route(runs, route => route.abort("failed"));
    await runButton.click(); await panel.getByRole("alert").waitFor();
    await page.unroute(runs);
  });
  await record("busy response", async () => {
    await page.route(runs, route => route.fulfill(mock(409, { code: "analysis_busy", message: "busy", run_id: "a".repeat(8) + "-" + "b".repeat(32) })));
    await runButton.click();
    await panel.getByRole("status").filter({ hasText: "已有其他分析" }).waitFor();
    await page.unroute(runs);
  });
  await record("stop polling without claiming backend cancellation", async () => {
    const runId = "c".repeat(8) + "-" + "d".repeat(32);
    const progress = `**/api/research/analysis/runs/${runId}`;
    let polls = 0;
    await page.route(runs, route => route.fulfill({ status: 202, contentType: "application/json", body: JSON.stringify({ run_id: runId, status: "queued" }) }));
    await page.route(progress, route => { polls++; return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ run_id: runId, status: "running", stage: "index_history", completed: 0, total: 1 }) }); });
    await runButton.click();
    await panel.getByRole("status").filter({ hasText: "index_history" }).waitFor();
    await panel.getByRole("button", { name: "停止等待", exact: true }).click();
    const count = polls;
    await page.waitForTimeout(1800);
    assert(polls === count, "Polling continued after stop");
    assert((await panel.innerText()).includes("后端任务可能继续运行"), "False cancellation claim");
    await page.unroute(runs); await page.unroute(progress);
  });
  await page.setViewportSize({ width: 1280, height: 960 });
  await record("restore real result after mocks", async () => {
    await panel.getByRole("button", { name: "查看分析归档", exact: true }).click();
    await panel.getByText("固定历史分析与输入批次，不能当作当前实时行情", { exact: true }).waitFor();
  });
  const quality = page.locator("section").filter({ has: page.getByRole("heading", { name: "指数数据质量与来源", exact: true }) });
  const qualityRequest = "**/api/research/market/data-quality?*";
  await record("A4 quality panel source failure", async () => {
    await page.route(qualityRequest, route => route.fulfill(mock(503, { code: "history_unavailable", message: "测试：质量面板数据源失败", attempts: [{ source: "sina", status: "failed" }] })));
    await quality.getByRole("button", { name: "检查近2年数据质量", exact: true }).click();
    await quality.getByRole("alert").filter({ hasText: "测试：质量面板数据源失败" }).waitFor();
    await page.unroute(qualityRequest);
  });
  await record("A4 quality panel database failure", async () => {
    await page.route(qualityRequest, route => route.fulfill(mock(503, { code: "history_archive_read_failed", message: "测试：质量面板数据库不可用" })));
    await quality.getByRole("button", { name: "检查近2年数据质量", exact: true }).click();
    await quality.getByRole("alert").filter({ hasText: "测试：质量面板数据库不可用" }).waitFor();
    await page.unroute(qualityRequest);
  });
  await record("A4 fixed history batch read failure", async () => {
    const path = "**/api/research/market/history/batches/*";
    await page.route(path, route => route.fulfill(mock(503, { code: "archive_unavailable", message: "测试：历史行情批次读取失败" })));
    await quality.getByRole("textbox", { name: "历史批次ID" }).fill(latest.metadata.input_batch_id);
    await quality.getByRole("button", { name: "查看固定归档", exact: true }).click();
    await quality.getByRole("alert").filter({ hasText: "测试：历史行情批次读取失败" }).waitFor();
    await page.unroute(path);
  });
  await record("navigation stops old run polling", async () => {
    const runId = "e".repeat(8) + "-" + "f".repeat(32);
    const progress = `**/api/research/analysis/runs/${runId}`;
    let polls = 0;
    await page.route(runs, route => route.fulfill({ status: 202, contentType: "application/json", body: JSON.stringify({ run_id: runId, status: "queued" }) }));
    await page.route(progress, route => { polls++; return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ run_id: runId, status: "running", stage: "index_history", completed: 0, total: 1 }) }); });
    await runButton.click(); await panel.getByRole("status").filter({ hasText: "index_history" }).waitFor();
    await page.goto("about:blank");
    const count = polls;
    await page.waitForTimeout(1800);
    assert(polls === count, "Polling continued after navigation");
    await page.unroute(runs); await page.unroute(progress);
    await page.goto("http://127.0.0.1:3000/research#all"); await runButton.waitFor();
  });
  assert(pageErrors.length === 0, JSON.stringify(pageErrors));
  return { checks, failures, uncaughtPageErrors: pageErrors, mockWarning: "Fault scenarios use browser routes; no real business database or source was stopped", analysisId: latest.analysis_id };
}
