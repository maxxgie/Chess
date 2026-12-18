// Drag-and-drop + workspace panels check.
export default async function run(page, ui) {
  await page.waitForSelector(".board-grid", { timeout: 15000 });
  await page.waitForFunction(() => !document.body.innerText.includes("Engine thinking"), null, { timeout: 20000 }).catch(() => { });
  await page.waitForTimeout(300);

  const statusBefore = await page.locator(".board-status").innerText();

  // --- drag g1 -> f3 (knight) with native HTML5 drag via DataTransfer
  const from = page.locator(".square[data-square='g1']");
  const to = page.locator(".square[data-square='f3']");
  const fromBox = await from.boundingBox();
  const toBox = await to.boundingBox();
  const beforeDrag = { g1: await page.locator(".square[data-square='g1'] .board-piece").count(), f3: await page.locator(".square[data-square='f3'] .board-piece").count() };

  await page.mouse.move(fromBox.x + fromBox.width / 2, fromBox.y + fromBox.height / 2);
  await page.mouse.down();
  await page.mouse.move(fromBox.x + fromBox.width / 2 + 30, fromBox.y + fromBox.height / 2 - 30, { steps: 6 });
  await page.waitForTimeout(80);
  const inFlight = await page.locator(".piece-in-flight").count();
  await page.mouse.move(toBox.x + toBox.width / 2, toBox.y + toBox.height / 2, { steps: 12 });
  await page.waitForTimeout(80);
  await page.mouse.up();
  await page.waitForTimeout(1200);
  const afterDrag = { g1: await page.locator(".square[data-square='g1'] .board-piece").count(), f3: await page.locator(".square[data-square='f3'] .board-piece").count() };

  // Try HTML5 drag-and-drop path (Playwright's dragTo uses it)
  let dnd = null;
  if (afterDrag.g1 === 1) {
    await page.locator(".square[data-square='g1']").dragTo(page.locator(".square[data-square='f3']"));
    await page.waitForTimeout(1000);
    dnd = { g1: await page.locator(".square[data-square='g1'] .board-piece").count(), f3: await page.locator(".square[data-square='f3'] .board-piece").count() };
  }

  const statusAfter = await page.locator(".board-status").innerText();

  // --- workspace panels: click each mode button and capture dock text / errors
  const panels = {};
  const modes = ["Grandmaster", "Analysis", "Training", "Replay", "Openings", "Play"];
  for (const mode of modes) {
    await page.locator(".mode-button", { hasText: mode }).first().click();
    await page.waitForTimeout(350);
    const rail = page.locator(".dock-rail .icon-button");
    const count = await rail.count();
    const tabs = [];
    for (let i = 0; i < count; i += 1) {
      await rail.nth(i).click();
      await page.waitForTimeout(900);
      const aside = page.locator(".workspace-dock");
      const text = await aside.locator(".dock-header").innerText().catch(() => "");
      const body = await aside.locator(".dock-body").innerText().catch(() => "");
      tabs.push({ header: text.replace(/\n/g, " | "), chars: body.length, preview: body.replace(/\s+/g, " ").slice(0, 180) });
    }
    panels[mode] = tabs;
  }

  return { statusBefore, beforeDrag, inFlight, afterDrag, dnd, statusAfter, panels };
}
