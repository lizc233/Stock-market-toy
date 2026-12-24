async (page) => {
  const checks = [];
  const errors = [];
  const mutations = [];
  page.on("pageerror", error => errors.push(error.message));
  page.on("request", request => { if (request.method() === "POST" && request.url().includes("/api/research/")) mutations.push(request.url()); });
  const assert = (condition, message) => { if (!condition) throw new Error(message); };
  await page.setViewportSize({ width: 1440, height: 1100 });
  const response = await page.request.get("http://127.0.0.1:8420/api/research/analysis/latest");
  assert(response.ok(), "A real latest snapshot is required for content parity verification");
  const snapshot = await response.json();
  await page.route("**/api/research/analysis/latest*", route => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(snapshot) }));
  await page.goto("http://127.0.0.1:3000/research#ndx");
  const panel = page.getByTestId("market-dimensions");
  const explorer = page.getByTestId("dimension-explorer");
  await explorer.getByRole("meter").first().waitFor();
  const format = value => value == null ? "—" : new Intl.NumberFormat("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(value);
  for (const key of ["trend", "risk"]) {
    const card = explorer.locator(`[data-dimension="${key}"]`);
    assert((await card.innerText()).includes(format(snapshot[key].score)), `${key} score changed`);
    assert(Number(await card.getByRole("meter").getAttribute("aria-valuenow")) === snapshot[key].score, `${key} meter changed source value`);
  }
  const breadth = explorer.locator('[data-dimension="breadth"]');
  assert(await breadth.getByRole("meter").count() === 0, "Unavailable breadth was shown as a numeric meter");
  checks.push("all three scores preserve real source values; unavailable breadth has no zero score");
  assert(await explorer.locator('details[open]').count() === 0, "Raw evidence should not dominate initial view");
  await panel.screenshot({ path: "output/playwright/dimension-reading-desktop.png" });
  checks.push("initial desktop view emphasizes summaries and highlights");

  for (const [key, name] of [["trend", "Trend"], ["risk", "Risk"]]) {
    const card = explorer.locator(`[data-dimension="${key}"]`);
    await card.getByRole("button").click();
    const region = explorer.getByRole("region", { name: `${name}原始指标与公式`, exact: true });
    await region.getByRole("button", { name: "关键指标", exact: true }).click();
    await region.getByText(`展开原始指标与公式 · ${name}`, { exact: true }).click();
    const records = Object.entries(snapshot[key].metrics);
    assert(await region.locator("[data-metric]").count() === records.length, `${name} lost a metric`);
    for (const [metricKey, metric] of records) {
      const article = region.locator(`[data-metric="${metricKey}"]`);
      const content = await article.innerText();
      assert(content.includes(metric.formula), `${name}/${metricKey} lost its formula`);
      assert(content.includes(String(metric.required_sessions)), `${name}/${metricKey} lost required sessions`);
      assert(content.includes(String(metric.contiguous_valid_sessions)), `${name}/${metricKey} lost contiguous count`);
      assert(content.includes(metric.window_start ?? "不足"), `${name}/${metricKey} lost window date`);
      assert(content.includes(format(metric.value)), `${name}/${metricKey} value changed`);
    }
    checks.push(`${name}: all ${records.length} original metric values, formulas and window evidence preserved`);
    await region.getByRole("button", { name: "评分拆解", exact: true }).click();
    for (const group of snapshot[key].components) {
      assert((await region.innerText()).includes(format(group.contribution_points)), `${name} contribution missing`);
    }
    assert((await region.innerText()).includes(snapshot[key].formula), `${name} main formula missing`);
    for (const [index, group] of snapshot[key].components.entries()) {
      const detail = region.locator("details").nth(index);
      await detail.locator("summary").click();
      assert((await detail.innerText()).includes(group.formula), `${name} lost group formula`);
      assert((await detail.locator("pre").innerText()) === JSON.stringify(group.terms, null, 2), `${name} lost original normalized terms`);
    }
    checks.push(`${name}: contribution chart retains formula and exact group values`);
    if (key === "trend") await panel.screenshot({ path: "output/playwright/dimension-contributions-desktop.png" });
    await region.getByRole("button", { name: "口径与证据", exact: true }).click();
    assert((await region.innerText()).includes(snapshot[key].algorithm_version), `${name} algorithm version missing`);
    checks.push(`${name}: dedicated evidence view preserves algorithm version`);
  }
  await breadth.getByRole("button").click();
  await explorer.getByRole("button", { name: "关键指标", exact: true }).click();
  assert((await explorer.innerText()).includes("不推测证券、发行人和多股本数量"), "Missing breadth data boundary");
  checks.push("unavailable breadth explains limits without invented members or signals");

  const trendButton = explorer.locator('[data-dimension="trend"]').getByRole("button");
  await trendButton.focus(); await page.keyboard.press("Enter");
  assert(await trendButton.getAttribute("aria-expanded") === "true", "Keyboard selection failed");
  checks.push("keyboard selection and expanded state accessible");
  await explorer.getByRole("button", { name: "关键指标", exact: true }).click();
  for (const width of [390, 768, 1024]) {
    await page.setViewportSize({ width, height: 900 });
    const layout = await explorer.evaluate(element => ({ document: document.documentElement.scrollWidth, viewport: innerWidth,
      nestedScrollers: [...element.querySelectorAll("*")].filter(node => node instanceof HTMLElement && ["auto", "scroll"].includes(getComputedStyle(node).overflowY) && node.scrollHeight > node.clientHeight + 1).length }));
    assert(layout.document === layout.viewport, `Horizontal overflow at ${width}: ${JSON.stringify(layout)}`);
    assert(layout.nestedScrollers === 0, "Long nested scroll panels remain");
    if (width === 390) await panel.screenshot({ path: "output/playwright/dimension-reading-mobile.png" });
  }
  checks.push("390/768/1024px layouts have no horizontal overflow or nested vertical scroll regions");
  await page.setViewportSize({ width: 1440, height: 1100 });
  assert(mutations.length === 0, "Changing presentation triggered an analysis or AI request");
  const unavailable = JSON.parse(JSON.stringify(snapshot));
  unavailable.trend.score = null; unavailable.trend.status = "unavailable";
  unavailable.trend.reasons = ["insufficient_250_contiguous_sessions"];
  for (const metric of Object.values(unavailable.trend.metrics)) metric.provisional_seed = true;
  await page.unroute("**/api/research/analysis/latest*");
  await page.route("**/api/research/analysis/latest*", route => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(unavailable) }));
  await page.reload();
  await explorer.getByText("不足250个连续有效交易日", { exact: true }).first().waitFor();
  assert(await explorer.locator('[data-dimension="trend"]').getByRole("meter").count() === 0, "Unavailable Trend still has a score meter");
  checks.push("explicit unavailable scenario keeps raw observations but no valid score meter (browser fixture)");
  await page.unroute("**/api/research/analysis/latest*");
  await page.route("**/api/research/analysis/latest*", route => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(snapshot) }));
  await page.reload(); await explorer.getByRole("meter").first().waitFor();
  assert(errors.length === 0, JSON.stringify(errors));
  await page.unroute("**/api/research/analysis/latest*");
  return { checks, pageErrors: errors, mutationRequests: mutations.length, analysisId: snapshot.analysis_id,
    inputBatchId: snapshot.metadata.input_batch_id, sourceDate: snapshot.metadata.as_of_trade_date,
    note: "Uses a frozen copy of an actual local API snapshot to compare every field. No new market data or model generation." };
}
