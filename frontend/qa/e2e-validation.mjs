// Full end-to-end validation of Grandmaster Chess Studio against the guide.
const API = "http://127.0.0.1:8765";

export default async function run(page) {
  const results = {};
  const errors = [];
  page.on("pageerror", (e) => errors.push("pageerror: " + e.message));
  page.on("console", (msg) => { if (msg.type() === "error") errors.push("console: " + msg.text()); });
  // The app uses window.confirm for destructive actions (draw/resign); accept them.
  page.on("dialog", (d) => d.accept());

  await page.goto(API);
  await page.waitForSelector(".board-grid", { timeout: 20000 });
  await page.waitForTimeout(500);

  const status = () => page.locator(".board-status").innerText().then((t) => t.replace(/\s+/g, " "));
  const post = (path, body) => page.evaluate(async ([p, b]) => {
    const r = await fetch(location.origin + p, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b ?? {}) });
    return r.ok ? r.json() : { __error: r.status };
  }, [path, body]);
  const get = (path) => page.evaluate(async (p) => (await fetch(location.origin + p)).json(), path);
  const waitStatus = async (re, timeout = 15000) => {
    const start = Date.now();
    while (Date.now() - start < timeout) {
      if (re.test(await status())) return true;
      await page.waitForTimeout(200);
    }
    return false;
  };
  const waitPly = async (n, timeout = 15000) => {
    const start = Date.now();
    while (Date.now() - start < timeout) {
      const s = await get("/api/state");
      if ((s.ply ?? 0) >= n) { await page.waitForTimeout(350); return true; }
      await page.waitForTimeout(200);
    }
    return false;
  };
  const openGame = async (fen) => {
    const start = fen ? fen : undefined;
    await post("/api/game/new", { start_fen: start, engine_side: null, enable_clock: false, white: "White", black: "Black" });
    await waitPly(0);
    await page.waitForTimeout(700);
  };
  const play = async (from, to, wait = 260) => {
    await page.locator(`.square[data-square='${from}']`).click();
    await page.waitForTimeout(80);
    await page.locator(`.square[data-square='${to}']`).click();
    await page.waitForTimeout(wait);
  };
  const pieceAt = (sq) => page.locator(`.square[data-square='${sq}'] .board-piece`).count();

  // ------------------------------------------------------------ 1. Initial load
  results.load = {
    squares: await page.locator(".square").count(),
    pieces: await page.locator(".board-piece").count(),
    workspaceModes: await page.locator(".mode-button").allInnerTexts(),
    connection: (await page.locator(".connection-state").innerText()).replace(/\s+/g, " "),
  };

  // -------------------------------------------- 2. Click-to-move + guidance arrows
  await openGame();
  await page.locator(".square[data-square='e2']").click();
  await page.waitForTimeout(250);
  results.guidance = {
    legalDots: await page.locator(".square.legal").count(),
    arrows: await page.locator(".guidance-layer .guidance-path").count(),
    selected: await page.locator(".square.selected").count(),
  };
  await page.locator(".square[data-square='e4']").click();
  await page.waitForTimeout(400);
  results.clickMove = { e2: await pieceAt("e2"), e4: await pieceAt("e4"), status: await status() };

  // -------------------------------------------- 3. Illegal move rejection
  await page.locator(".square[data-square='e4']").click(); // white pawn on e4
  await page.waitForTimeout(150);
  await page.locator(".square[data-square='e5']").click(); // illegal: blocked
  await page.waitForTimeout(400);
  results.illegal = {
    e4: await pieceAt("e4"), e5: await pieceAt("e5"),
    ply: (await get("/api/state")).ply,
    errorToast: await page.locator("[role='alert']").count(),
  };

  // -------------------------------------------- 4. Undo / Redo
  await page.locator(".palette-button", { hasText: "Undo" }).click();
  await page.waitForTimeout(600);
  const undoed = { e2: await pieceAt("e2"), e4: await pieceAt("e4"), ply: (await get("/api/state")).ply };
  await page.locator(".palette-button", { hasText: "Redo" }).click();
  await page.waitForTimeout(600);
  results.undoRedo = { undo: undoed, redo: { e4: await pieceAt("e4"), ply: (await get("/api/state")).ply } };

  // -------------------------------------------- 5. Drag-and-drop (native HTML5)
  await openGame();
  await page.locator(".square[data-square='d2']").dragTo(page.locator(".square[data-square='d4']"));
  await page.waitForTimeout(500);
  results.drag = { d2: await pieceAt("d2"), d4: await pieceAt("d4"), status: await status() };

  // -------------------------------------------- 6. Castling + guidance
  await openGame("r3k2r/pppppppp/8/8/8/8/PPPPPPPP/R3K2R w KQkq - 0 1");
  await page.locator(".square[data-square='e1']").click();
  await page.waitForTimeout(150);
  const castleLegal = await page.locator(".square[data-square='g1'].legal").count();
  await page.locator(".square[data-square='g1']").click();
  await page.waitForTimeout(500);
  results.castling = {
    castleLegal,
    kingG1: await page.locator(".square[data-square='g1'] .board-piece").getAttribute("aria-label").catch(() => null),
    rookF1: await page.locator(".square[data-square='f1'] .board-piece").getAttribute("aria-label").catch(() => null),
    e1: await pieceAt("e1"),
  };

  // -------------------------------------------- 7. Promotion (picker + knight)
  await openGame("4k3/P7/8/8/8/8/8/4K3 w - - 0 1");
  await page.locator(".square[data-square='a7']").click();
  await page.waitForTimeout(120);
  await page.locator(".square[data-square='a8']").click();
  await page.waitForTimeout(350);
  const picker = await page.locator(".promotion-option").count();
  await page.locator(".promotion-option").nth(3).click(); // knight
  await page.waitForTimeout(500);
  results.promotion = {
    picker,
    a8: await page.locator(".square[data-square='a8'] .board-piece").getAttribute("aria-label").catch(() => null),
  };

  // -------------------------------------------- 8. En passant
  await openGame("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1");
  await page.locator(".square[data-square='e5']").click();
  await page.waitForTimeout(150);
  const epLegal = await page.locator(".square[data-square='d6'].legal").count();
  await page.locator(".square[data-square='d6']").click();
  await page.waitForTimeout(500);
  results.enPassant = {
    epLegal,
    e5: await pieceAt("e5"),
    d5: await pieceAt("d5"),
    d6: await page.locator(".square[data-square='d6'] .board-piece").getAttribute("aria-label").catch(() => null),
  };

  // -------------------------------------------- 9. Checkmate
  await openGame();
  await play("f2", "f3"); await play("e7", "e5"); await play("g2", "g4"); await play("d8", "h4");
  await page.waitForTimeout(600);
  results.checkmate = {
    overlay: (await page.locator(".result-card").innerText().catch(() => "")).replace(/\s+/g, " "),
    checkSquare: await page.locator(".square.check").count(),
    status: await status(),
  };

  // -------------------------------------------- 10. Stalemate
  await openGame("k7/2Q5/8/8/8/8/8/7K b - - 0 1");
  await page.waitForTimeout(900);
  results.stalemate = {
    overlay: (await page.locator(".result-card").innerText().catch(() => "")).replace(/\s+/g, " "),
    status: await status(),
  };

  // -------------------------------------------- 11. Resignation
  await openGame();
  await page.locator(".palette-button", { hasText: "Resign" }).click();
  await page.waitForTimeout(900);
  results.resign = {
    overlay: (await page.locator(".result-card").innerText().catch(() => "")).replace(/\s+/g, " "),
    result: (await get("/api/state")).result,
  };

  // -------------------------------------------- 12. Draw offer (accept / decline)
  await openGame();
  await page.locator(".palette-button", { hasText: "Draw" }).click();
  await page.waitForTimeout(900);
  const offerOverlay = (await page.locator(".result-card").innerText().catch(() => "")).replace(/\s+/g, " ");
  await page.locator(".result-card .soft-button", { hasText: "Decline" }).click();
  await page.waitForTimeout(700);
  const declined = await page.locator(".result-card").count();
  await page.locator(".palette-button", { hasText: "Draw" }).click();
  await page.waitForTimeout(900);
  await page.locator(".result-card .gold-button", { hasText: "Accept" }).click();
  await page.waitForTimeout(900);
  results.draw = {
    offerOverlay,
    declinedOverlayGone: declined === 0,
    acceptedOverlay: (await page.locator(".result-card").innerText().catch(() => "")).replace(/\s+/g, " "),
    result: (await get("/api/state")).result,
  };

  // -------------------------------------------- 13. Clock: bullet with increment, ticking & switch
  await page.locator(".result-card .gold-button", { hasText: /New game/i }).click();
  await page.waitForSelector(".new-game-modal");
  await page.locator(".new-game-modal .chip", { hasText: "Engine" }).click();
  await page.locator(".new-game-modal .chip", { hasText: "White" }).first().click();
  await page.locator(".new-game-modal .chip", { hasText: "Blitz 3+2" }).click();
  await page.waitForTimeout(120);
  await page.locator(".new-game-modal .gold-button", { hasText: "Start game" }).click();
  await page.waitForTimeout(700);
  const c0 = await page.locator(".clock-pill").allInnerTexts();
  const activeBefore = await page.locator(".clock-pill.active").getAttribute("aria-label");
  await page.waitForTimeout(1600);
  const activeBeforeText = (await page.locator(".clock-pill.active").innerText()).replace(/\s+/g, " ");
  await play("d2", "d4", 300);
  // Clock switches to black immediately after the move.
  const activeAfter = await page.locator(".clock-pill.active").getAttribute("aria-label");
  const engineDone = await waitStatus(/White to move/i, 20000);
  const c1 = await page.locator(".clock-pill").allInnerTexts();
  results.clock = { initial: c0, activeBefore, activeTicked: activeBeforeText, activeAfterMove: activeAfter, engineDone, afterEngine: c1 };

  // -------------------------------------------- 14. Untimed hides the clock
  await page.locator(".palette-button", { hasText: "New" }).click();
  await page.waitForSelector(".new-game-modal");
  await page.locator(".new-game-modal .chip", { hasText: "Untimed" }).click();
  await page.waitForTimeout(120);
  await page.locator(".new-game-modal .gold-button", { hasText: "Start game" }).click();
  await page.waitForTimeout(700);
  results.untimed = { clockPills: await page.locator(".clock-pill").count() };

  // -------------------------------------------- 15. Engine vs human game (play as black, engine moves first)
  await page.locator(".palette-button", { hasText: "New" }).click();
  await page.waitForSelector(".new-game-modal");
  await page.locator(".new-game-modal .chip", { hasText: "Engine" }).click();
  await page.locator(".new-game-modal .chip", { hasText: "Black" }).first().click();
  await page.locator(".new-game-modal .chip", { hasText: "Untimed" }).click();
  await page.waitForTimeout(120);
  await page.locator(".new-game-modal .gold-button", { hasText: "Start game" }).click();
  const engineFirst = await waitPly(1, 20000);
  await page.waitForTimeout(500);
  results.playAsBlack = {
    engineFirst,
    bottomSide: await page.locator(".player-row[data-side]").last().getAttribute("data-side"),
    status: await status(),
  };

  // -------------------------------------------- 16. Analysis workspace (multiPV + evaluation)
  await page.locator(".mode-button", { hasText: "Analysis" }).click();
  await page.waitForTimeout(300);
  await page.locator(".dock-rail .icon-button").first().click();
  await page.waitForTimeout(3500);
  results.analysis = {
    header: (await page.locator(".workspace-dock .dock-header").innerText()).replace(/\n/g, " | "),
    evalScore: (await page.locator(".eval-score").innerText().catch(() => "")).trim(),
    lines: await page.locator(".line-row").count(),
    figures: await page.locator(".eval-graph").count(),
  };

  // -------------------------------------------- 17. Coach (explicit request)
  await page.locator(".mode-button", { hasText: "Grandmaster" }).click();
  await page.waitForTimeout(300);
  const rail = page.locator(".dock-rail .icon-button");
  const rc = await rail.count();
  for (let i = 0; i < rc; i += 1) {
    await rail.nth(i).click();
    await page.waitForTimeout(250);
    if ((await page.locator(".workspace-dock .dock-header").innerText()).includes("Coach")) break;
  }
  await page.locator(".workspace-dock .chip", { hasText: "Level 1" }).first().click();
  await page.waitForFunction(() => {
    const t = document.querySelector(".coach-answer")?.textContent ?? "";
    return t.length > 40 && !t.includes("Studying");
  }, null, { timeout: 25000 }).catch(() => { });
  results.coach = { answer: ((await page.locator(".coach-answer").innerText()) || "").replace(/\s+/g, " ").slice(0, 180) };

  // -------------------------------------------- 18. Opening explorer (browse, search, study, train, repertoire)
  await page.locator(".mode-button", { hasText: "Openings" }).click();
  await page.waitForTimeout(300);
  await page.locator(".dock-rail .icon-button").first().click();
  await page.waitForTimeout(1500);
  const openingRows = await page.locator(".workspace-dock .game-row").count();
  await page.locator(".workspace-dock input[aria-label='Search openings']").fill("italian");
  await page.waitForTimeout(500);
  const filteredRows = await page.locator(".workspace-dock .game-row").count();
  await page.locator(".workspace-dock .game-row").first().click();
  await page.waitForTimeout(900);
  const studyText = (await page.locator(".workspace-dock .dock-body").innerText()).replace(/\s+/g, " ");
  const loadBtn = page.locator(".workspace-dock .gold-button", { hasText: "Load on board" });
  await loadBtn.click().catch(() => { });
  await page.waitForTimeout(900);
  const afterLoad = (await page.locator(".board-status").innerText()).replace(/\s+/g, " ");
  results.openings = {
    rows: openingRows,
    filteredItalian: filteredRows,
    studyHasPlans: /plans & ideas|Plans & Ideas/i.test(studyText),
    studySnippet: studyText.slice(0, 200),
    afterLoad,
  };

  // -------------------------------------------- 19. Training (puzzles + solve check)
  await page.locator(".mode-button", { hasText: "Training" }).click();
  await page.waitForTimeout(300);
  await page.locator(".dock-rail .icon-button").first().click();
  await page.waitForTimeout(1200);
  const loadPuzzle = page.locator(".workspace-dock .gold-button", { hasText: /Load position|Restart puzzle/ }).first();
  if (await loadPuzzle.count()) { await loadPuzzle.click(); await page.waitForTimeout(900); }
  const puzzleBody = (await page.locator(".workspace-dock .dock-body").innerText()).replace(/\s+/g, " ");
  results.training = {
    hasPuzzle: /Puzzle \d+ of \d+/.test(puzzleBody),
    status: await status(),
    snippet: puzzleBody.slice(0, 200),
  };

  // -------------------------------------------- 20. Replay (from a saved/example line via the API)
  const line = ["e2e4", "e7e5", "g1f3", "b8c6", "f1b5"];
  const lineRes = await page.evaluate(async (moves) => {
    const r = await fetch(location.origin + "/api/replay/line", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ moves }) });
    return r.json();
  }, line);
  results.replayApi = { moves: lineRes.moves?.length, finalFen: lineRes.final_fen ? "ok" : null };

  // -------------------------------------------- 21. Game review (accuracy, classification)
  await openGame();
  await play("e2", "e4"); await play("e7", "e5"); await play("f1", "c4"); await play("b8", "c6");
  await play("d1", "h5"); await play("g8", "f6"); await play("h5", "f7"); // mate-ish blunder
  await page.waitForTimeout(4200); // let the background review finish
  const stateForReview = await get("/api/state");
  results.review = { plies: stateForReview.ply, status: await status() };

  // -------------------------------------------- 22. Settings (toggle coordinates + board finish + clock style)
  await page.locator(".palette-button[title='Settings']").click();
  await page.waitForTimeout(500);
  const coordsOn = await page.locator(".coord-file").count();
  await page.locator(".workspace-dock .soft-button", { hasText: "Coordinates" }).first().click();
  await page.waitForTimeout(300);
  const coordsOff = await page.locator(".coord-file").count();
  await page.locator(".workspace-dock .soft-button", { hasText: "Coordinates" }).first().click();
  await page.waitForTimeout(200);
  const swatches = await page.locator(".workspace-dock .swatch").count();
  await page.locator(".workspace-dock .swatch").nth(1).click();
  await page.waitForTimeout(300);
  const boardColor = await page.locator(".square.dark").first().evaluate((el) => getComputedStyle(el).backgroundColor);
  await page.locator(".workspace-dock select").nth(1).selectOption("digital").catch(() => { });
  await page.waitForTimeout(300);
  results.settings = {
    coordsOn, coordsOff, coordsRestored: await page.locator(".coord-file").count(),
    swatches, boardColorAfterSwap: boardColor,
    clockStyle: await page.locator(".workspace-dock select").nth(1).inputValue().catch(() => null),
  };
  // restore classic finish
  await page.locator(".workspace-dock .swatch").nth(0).click();
  await page.locator(".workspace-dock select").nth(1).selectOption("classic").catch(() => { });

  results.consoleErrors = errors.slice(0, 10);
  return results;
}
