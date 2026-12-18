// Verify game review (accuracy, classification) via the Review tab in the Replay workspace.
export default async function run(page) {
  await page.goto("http://127.0.0.1:8765");
  await page.waitForSelector(".board-grid", { timeout: 20000 });
  await page.waitForTimeout(500);

  const post = (path, body) => page.evaluate(async ([p, b]) => {
    const r = await fetch(location.origin + p, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b ?? {}) });
    return r.json();
  }, [path, body]);

  // Start a fresh game via API (clears puzzle), then play scholar's mate with blunders by click.
  await post("/api/game/new", { engine_side: null, enable_clock: false, white: "White", black: "Black" });
  await page.waitForTimeout(800);
  const play = async (from, to) => {
    await page.locator(`.square[data-square='${from}']`).click();
    await page.waitForTimeout(80);
    await page.locator(`.square[data-square='${to}']`).click();
    await page.waitForTimeout(220);
  };
  // A game with a big blunder: 1.e4 e5 2.Qh5 Nc6 3.Bc4 Nf6?? 4.Qxf7#
  await play("e2", "e4"); await play("e7", "e5");
  await play("d1", "h5"); await play("b8", "c6");
  await play("f1", "c4"); await play("g8", "f6");
  await page.waitForTimeout(400);

  // Open Replay workspace → find the Review tab
  await page.locator(".mode-button", { hasText: "Replay" }).click();
  await page.waitForTimeout(400);
  const rail = page.locator(".dock-rail .icon-button");
  const n = await rail.count();
  let header = "";
  for (let i = 0; i < n; i += 1) {
    await rail.nth(i).click();
    await page.waitForTimeout(250);
    header = await page.locator(".workspace-dock .dock-header").innerText();
    if (header.includes("Game review")) break;
  }
  // Wait for the debounced auto-review to complete (accuracy tiles appear)
  await page.waitForFunction(() => document.querySelector(".workspace-dock .dock-body")?.textContent?.includes("accuracy"), null, { timeout: 30000 }).catch(() => { });
  await page.waitForTimeout(500);
  const body = (await page.locator(".workspace-dock .dock-body").innerText()).replace(/\s+/g, " ");
  const moveList = await page.locator(".workspace-dock .move-row").count();
  return { header: header.replace(/\n/g, " | "), snippet: body.slice(0, 500), moveRows: moveList };
}
