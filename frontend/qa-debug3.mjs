export default async function run(page, ui) {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('http://127.0.0.1:8765/');
  await page.waitForSelector('.board-grid');
  await page.waitForTimeout(700);
  const out = await page.evaluate(async () => {
    const sleep = (ms) => new Promise(r => setTimeout(r, ms));
    const result = {};
    const boxBefore = document.querySelector('.board-frame').getBoundingClientRect();
    document.querySelector('[data-square="e2"]').click();
    await sleep(150);
    const e2 = document.querySelector('[data-square="e2"]');
    const e4 = document.querySelector('[data-square="e4"]');
    result.afterFirst = {
      selected: [...document.querySelectorAll('.selected')].map(x => x.dataset.square),
      legal: [...document.querySelectorAll('.legal')].map(x => x.dataset.square),
      e2: e2.className,
      e4: e4.className,
    };
    const boxAfter = document.querySelector('.board-frame').getBoundingClientRect();
    result.geometry = { before: { x: boxBefore.x, y: boxBefore.y, w: boxBefore.width }, after: { x: boxAfter.x, y: boxAfter.y, w: boxAfter.width } };
    e4.click();
    await sleep(900);
    result.afterSecond = {
      e4Piece: !!document.querySelector('[data-square="e4"] .board-piece'),
      e2Piece: !!document.querySelector('[data-square="e2"] .board-piece'),
      status: document.querySelector('.board-status')?.textContent,
      selected: document.querySelectorAll('.selected').length,
    };
    return result;
  });
  return out;
}
