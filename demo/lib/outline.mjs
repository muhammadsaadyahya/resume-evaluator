// Square outline around one part of the screen. Only one exists at a time: showing a new one
// removes the old one first. Takes one locator, or several to draw a single box around all of them.
const FADE = 180;

export function createOutline(page, sleep) {
  async function clear() {
    const had = await page.evaluate(() => {
      const els = document.querySelectorAll(".__demo-outline");
      els.forEach((el) => { el.style.opacity = "0"; setTimeout(() => el.remove(), 170); });
      return els.length > 0;
    });
    if (had) await sleep(FADE);
  }

  async function show(target, pad = 8) {
    await clear();
    const boxes = [];
    for (const loc of [target].flat()) {
      for (const el of await loc.all()) {
        const b = await el.boundingBox();
        if (b) boxes.push(b);
      }
    }
    if (!boxes.length) throw new Error("outline: nothing visible to outline");
    const x = Math.min(...boxes.map((b) => b.x)) - pad;
    const y = Math.min(...boxes.map((b) => b.y)) - pad;
    const right = Math.max(...boxes.map((b) => b.x + b.width)) + pad;
    const bottom = Math.max(...boxes.map((b) => b.y + b.height)) + pad;
    await page.evaluate(({ x, y, w, h }) => {
      const el = document.createElement("div");
      el.className = "__demo-outline";
      el.style.cssText = `position:fixed;left:${x}px;top:${y}px;width:${w}px;height:${h}px;box-sizing:border-box;
        border:4px solid #facc15;border-radius:0;box-shadow:0 0 0 2px rgba(0,0,0,.65),0 0 22px rgba(250,204,21,.45);
        z-index:2147483640;pointer-events:none;opacity:0;transition:opacity .16s ease`;
      document.body.appendChild(el);
      requestAnimationFrame(() => requestAnimationFrame(() => (el.style.opacity = "1")));
    }, { x, y, w: right - x, h: bottom - y });
  }
  return { show, clear };
}
