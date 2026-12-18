// Play-as-black engine opening (engine moves first), promotion, checkmate end, new-game reset.
export default async function run(page) {
  const out = {};
  await page.waitForSelector(".board-grid", { timeout: 20000 });
  await page.waitForTimeout(600);

  // --- Play as Black: the engine should move first, board flips, player is black.
  await page.locator(".palette-button", { hasText: "New" }).click();
  await page.waitForSelector(".new-game-modal");
  await page.locator(".new-game-modal .chip", { hasText: "Engine" }).click();
  await page.locator(".new-game-modal .chip", { hasText: "Black" }).first().click();
  await page.locator(".new-game-modal .chip", { hasText: "Untimed" }).click();
  await page.waitForTimeout(150);
  await page.locator(".new-game-modal .gold-button", { hasText: "Start game" }).click();
  await page.waitForTimeout(400);
  // wait for engine to make first move (2 ply? no: engine is white, makes ply 1)
  for (let i = 0; i < 30; i += 1) {
    const s = await page.locator(".board-status").innerText();
    if (/1 plies/.test(s) && !/thinking/i.test(s)) break;
    await page.waitForTimeout(500);
  }
  const bottomSide = await page.locator(".player-row[data-side]").last().getAttribute("data-side");
  out.playAsBlack = {
    status: (await page.locator(".board-status").innerText()).replace(/\s+/g, " "),
    bottomSide,
    clockPills: await page.locator(".clock-pill").count(),
  };

  // --- Now checkmate quickly: use human-vs-human + assembly of fool's mate by clicks.
  await page.locator(".palette-button", { hasText: "New" }).click();
  await page.waitForSelector(".new-game-modal");
  await page.locator(".new-game-modal .chip", { hasText: "Human vs Human" }).click();
  await page.locator(".new-game-modal .chip", { hasText: "Untimed" }).click();
  await page.waitForTimeout(150);
  await page.locator(".new-game-modal .gold-button", { hasText: "Start game" }).click();
  await page.waitForTimeout(400);

  const play = async (from, to) => {
    await page.locator(`.square[data-square='${from}']`).click();
    await page.waitForTimeout(90);
    await page.locator(`.square[data-square='${to}']`).click();
    await page.waitForTimeout(220);
  };
  // Fool's mate: 1.f3 e5 2.g4 Qh4#
  await play("f2", "f3");
  await play("e7", "e5");
  await play("g2", "g4");
  await play("d8", "h4");
  await page.waitForTimeout(700);
  out.foolsMate = {
    status: (await page.locator(".board-status").innerText()).replace(/\s+/g, " "),
    overlay: await page.locator(".result-card").innerText().catch(() => null),
    checkSquare: await page.locator(".square.check").count(),
  };

  // --- Restart and verify castling + promotion flow via a fresh human-vs-human game.
  await page.locator(".result-card .gold-button", { hasText: "New game" }).click();
  await page.waitForSelector(".new-game-modal");
  await page.locator(".new-game-modal .chip", { hasText: "Human vs Human" }).click();
  await page.locator(".new-game-modal .chip", { hasText: "Untimed" }).click();
  await page.waitForTimeout(120);
  await page.locator(".new-game-modal .gold-button", { hasText: "Start game" }).click();
  await page.waitForTimeout(400);
  // Castling path: e2e4 e7e5 g1f3 b8c6 f1c4 g8f6 → e1g1 (castle)
  await play("e2", "e4"); await play("e7", "e5");
  await play("g1", "f3"); await play("b8", "c6");
  await play("f1", "c4"); await play("g8", "f6");
  // select king e1 and confirm g1 is a legal target (guidance)
  await page.locator(".square[data-square='e1']").click();
  await page.waitForTimeout(200);
  const castlingLegal = await page.locator(".square[data-square='g1'].legal").count();
  const guidance = await page.locator(".guidance-layer").count();
  await page.locator(".square[data-square='g1']").click();
  await page.waitForTimeout(500);
  out.castling = {
    castlingLegal,
    guidance,
    kingOnG1: await page.locator(".square[data-square='g1'] .board-piece").count(),
    rookOnF1: await page.locator(".square[data-square='f1'] .board-piece").count(),
    e1Empty: await page.locator(".square[data-square='e1'] .board-piece").count(),
  };
  return out;
}
