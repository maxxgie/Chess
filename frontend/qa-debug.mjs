export default async function run(page, ui) {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('http://127.0.0.1:8765/');
  await page.waitForSelector('.board-grid');
  await page.waitForTimeout(500);
  const box = await page.locator('[data-square="e2"]').boundingBox();
  const before = await page.evaluate(({ x, y }) => {
    const el = document.elementFromPoint(x, y);
    const sq = el?.closest('.square');
    return { tag: el?.tagName, cls: el?.className, sq: sq?.getAttribute('data-square'), html: sq?.innerHTML?.slice(0, 100) };
  }, { x: box.x + box.width / 2, y: box.y + box.height / 2 });
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  await page.waitForTimeout(200);
  const after = await page.evaluate(() => {
    const e2 = document.querySelector('[data-square="e2"]');
    const e4 = document.querySelector('[data-square="e4"]');
    return { e2cls: e2?.className, e4cls: e4?.className, selected: document.querySelectorAll('.selected').length, legal: document.querySelectorAll('.legal').length, status: document.querySelector('.board-status')?.textContent };
  });
  const direct = await page.evaluate(() => {
    const e2 = document.querySelector('[data-square="e2"]');
    e2?.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    return document.querySelectorAll('.selected').length;
  });
  return { box, before, after, direct };
}
