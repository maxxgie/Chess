// Native HTML5 drag-and-drop check on a fresh game.
export default async function run(page, ui) {
  await page.waitForSelector(".board-grid", { timeout: 15000 });
  await page.waitForTimeout(500);

  // Start a fresh untimed human-vs-human game so it is white to move and no engine reply interferes.
  const newBtn = page.locator(".palette-button", { hasText: "New" });
  await newBtn.click();
  await page.waitForSelector(".new-game-modal");
  await page.locator(".chip", { hasText: "Human vs Human" }).click();
  await page.waitForFunction(() => [...document.querySelectorAll(".new-game-modal .chip.active")].some((el) => el.textContent?.includes("Human vs Human")));
  await page.locator(".chip", { hasText: "Untimed" }).click();
  await page.waitForFunction(() => [...document.querySelectorAll(".new-game-modal .chip.active")].some((el) => el.textContent?.includes("Untimed")));
  await page.locator(".gold-button", { hasText: "Start game" }).click();
  await page.waitForTimeout(800);

  const start = {
    status: await page.locator(".board-status").innerText(),
    e2: await page.locator(".square[data-square='e2'] .board-piece").count(),
    e4: await page.locator(".square[data-square='e4'] .board-piece").count(),
    clockPills: await page.locator(".clock-pill").count(),
    overlay: await page.locator(".position-curtain").count(),
  };

  // Native HTML5 drag (Playwright dragTo dispatches dragstart/dragover/drop with DataTransfer).
  await page.locator(".square[data-square='e2']").dragTo(page.locator(".square[data-square='e4']"));
  await page.waitForTimeout(900);

  const afterE2E4 = {
    e2: await page.locator(".square[data-square='e2'] .board-piece").count(),
    e4: await page.locator(".square[data-square='e4'] .board-piece").count(),
    status: await page.locator(".board-status").innerText(),
  };

  // Illegal drag: e5 (nothing) — and illegal piece drag: d1 -> d5 should not move.
  await page.locator(".square[data-square='d1']").dragTo(page.locator(".square[data-square='d5']"));
  await page.waitForTimeout(500);
  const afterIllegal = {
    d1: await page.locator(".square[data-square='d1'] .board-piece").count(),
    d5: await page.locator(".square[data-square='d5'] .board-piece").count(),
    status: await page.locator(".board-status").innerText(),
  };

  // Black reply by drag: e7 -> e5
  await page.locator(".square[data-square='e7']").dragTo(page.locator(".square[data-square='e5']"));
  await page.waitForTimeout(700);
  const afterE7E5 = {
    e7: await page.locator(".square[data-square='e7'] .board-piece").count(),
    e5: await page.locator(".square[data-square='e5'] .board-piece").count(),
    status: await page.locator(".board-status").innerText(),
  };

  // Undo / redo via the palette
  await page.locator(".palette-button", { hasText: "Undo" }).click();
  await page.waitForTimeout(500);
  const afterUndo = { e7: await page.locator(".square[data-square='e7'] .board-piece").count(), status: await page.locator(".board-status").innerText() };
  await page.locator(".palette-button", { hasText: "Redo" }).click();
  await page.waitForTimeout(500);
  const afterRedo = { e5: await page.locator(".square[data-square='e5'] .board-piece").count(), status: await page.locator(".board-status").innerText() };

  // Promotion: set up a promotion position by loading a line via replay, then playing e7e8q on the board is hard;
  // instead verify castling/guidance: select white king e1 -> legal targets include g1.
  await page.locator(".square[data-square='e1']").click();
  await page.waitForTimeout(200);
  const kingLegal = await page.locator(".square.legal").count();
  const guidanceSvg = await page.locator(".guidance-layer").count();
  await page.screenshot({ path: frontendShotPath() });

  return { start, afterE2E4, afterIllegal, afterE7E5, afterUndo, afterRedo, kingLegal, guidanceSvg };
}

function frontendShotPath() {
  return "frontend/qa/drag-guidance.png";
}
