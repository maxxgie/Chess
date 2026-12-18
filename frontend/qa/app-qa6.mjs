// Promotion (picker + knight underpromotion), en passant, stalemate overlay, draw offer flow.
export default async function run(page) {
  const out = {};
  await page.waitForSelector(".board-grid", { timeout: 20000 });
  await page.waitForTimeout(600);

  const newFromFen = async (fen) => {
    await page.evaluate(async (f) => {
      await fetch("http://127.0.0.1:8765/api/game/new", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ start_fen: f, engine_side: null, enable_clock: false, white: "You", black: "Opponent", human_player: "You" }),
      });
    }, fen);
    // wait for polling to apply (up to 4s)
    await page.waitForTimeout(2500);
  };
  const play = async (from, to) => {
    await page.locator(`.square[data-square='${from}']`).click();
    await page.waitForTimeout(90);
    await page.locator(`.square[data-square='${to}']`).click();
    await page.waitForTimeout(350);
  };

  // ---------- Promotion: white pawn on a7, kings only elsewhere
  await newFromFen("4k3/P7/8/8/8/8/8/4K3 w - - 0 1");
  out.promoSetup = (await page.locator(".board-status").innerText()).replace(/\s+/g, " ");
  await page.locator(".square[data-square='a7']").click();
  await page.waitForTimeout(150);
  await page.locator(".square[data-square='a8']").click();
  await page.waitForTimeout(350);
  out.promoPicker = {
    visible: await page.locator(".promotion-card").count(),
    options: await page.locator(".promotion-option").count(),
  };
  // Pick a knight (underpromotion)
  await page.locator(".promotion-option").nth(3).click();
  await page.waitForTimeout(700);
  out.promoDone = {
    a8Piece: await page.locator(".square[data-square='a8'] .board-piece").getAttribute("aria-label").catch(() => null),
    status: (await page.locator(".board-status").innerText()).replace(/\s+/g, " "),
    overlay: await page.locator(".result-card").count(),
  };

  // ---------- En passant: white pawn e5, black just played d7-d5 → set FEN with ep target d6
  await newFromFen("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1");
  await page.locator(".square[data-square='e5']").click();
  await page.waitForTimeout(150);
  const epLegal = await page.locator(".square[data-square='d6'].legal").count();
  await page.locator(".square[data-square='d6']").click();
  await page.waitForTimeout(600);
  out.enPassant = {
    epLegal,
    e5Empty: await page.locator(".square[data-square='e5'] .board-piece").count(),
    d6WhitePawn: await page.locator(".square[data-square='d6'] .board-piece").getAttribute("aria-label").catch(() => null),
    d5Empty: await page.locator(".square[data-square='d5'] .board-piece").count(),
  };

  // ---------- Stalemate: black to move, Kf8 vs Kf6+Q? Use classic: black king a8, white king c7? Let's use K a8, white Q b6? 
  // Position: black to move, black Ka8, white Kc7? no. Classic stalemate: Black Ka8, White Kc7?? Use FEN: k7/2Q5/8/8/8/8/8/7K b - - 0 1 -> Qc7 stalemate? Qc7 attacks a7,b7,b8,a? 
  // Ka8: Qc7 attacks b8 (diag) and b7 (file/rank) and a? Qc7 along rank 7: a7,b7. Ka8 squares: a7 (attacked by Q), b7 (Q), b8 (Q diag c7-b8). Not in check? Qc7 attacks a8? no. Stalemate.
  await newFromFen("k7/2Q5/8/8/8/8/8/7K b - - 0 1");
  await page.waitForTimeout(900);
  out.stalemate = {
    status: (await page.locator(".board-status").innerText()).replace(/\s+/g, " "),
    overlay: (await page.locator(".result-card").innerText().catch(() => "")).replace(/\s+/g, " "),
  };

  // ---------- Draw offer (human vs human): offer → overlay → decline → offer → accept
  await newFromFen("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1");
  await page.locator(".palette-button", { hasText: "Draw" }).click();
  await page.waitForTimeout(500);
  out.drawOffer = {
    overlay: (await page.locator(".result-card").innerText().catch(() => "")).replace(/\s+/g, " "),
  };
  await page.locator(".result-card .soft-button", { hasText: "Decline" }).click();
  await page.waitForTimeout(500);
  out.drawDeclined = {
    overlayGone: await page.locator(".result-card").count(),
    drawEnabled: await page.locator(".palette-button", { hasText: "Draw" }).isEnabled().catch(() => null),
  };
  // Offer again and accept
  await page.locator(".palette-button", { hasText: "Draw" }).click();
  await page.waitForTimeout(500);
  await page.locator(".result-card .gold-button", { hasText: "Accept" }).click();
  await page.waitForTimeout(500);
  out.drawAccepted = {
    overlay: (await page.locator(".result-card").innerText().catch(() => "")).replace(/\s+/g, " "),
    status: (await page.locator(".board-status").innerText()).replace(/\s+/g, " "),
  };
  return out;
}
