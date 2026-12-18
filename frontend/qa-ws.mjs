export default async function run(page, ui) {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('http://127.0.0.1:8765/');
  await page.waitForSelector('.board-grid');
  await page.waitForTimeout(800);
  const logs = [];
  page.on('console', m => logs.push(m.type() + ':' + m.text()));
  const result = await page.evaluate(async () => {
    const ws = new WebSocket('ws://127.0.0.1:8765/api/ws');
    return await new Promise((resolve) => {
      const out = [];
      ws.onopen = () => { out.push('open'); ws.send(JSON.stringify({ action: 'get_state' })); };
      ws.onmessage = (e) => { out.push(String(e.data).slice(0, 180)); resolve(out); };
      ws.onerror = () => { out.push('ws-error'); resolve(out); };
      setTimeout(() => resolve(out), 3000);
    });
  });
  const state = await page.evaluate(async () => (await fetch('http://127.0.0.1:8765/api/state')).json().then(x => ({ turn: x.turn, moves: x.moves.length, pieces: Object.keys(x.piece_map).length })));
  return { result, state, logs };
}
