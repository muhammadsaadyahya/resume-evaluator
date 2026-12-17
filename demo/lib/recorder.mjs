// Generic Playwright recorder. The project supplies the scene actions (project.mjs);
// this file supplies the cursor, title cards, pacing helpers and the timing log the timeline uses.
import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright";
import { cardHtml } from "./cards.mjs";
import { createOutline } from "./outline.mjs";
import { KEEP_AFTER_CUT, KEEP_BEFORE_CUT } from "./timeline.mjs";
import { wordsFile } from "./tts.mjs";
import { OUT_DIR, findTool, log, readJson, run, sleep, writeJson } from "./util.mjs";

export const TIMINGS_FILE = path.join(OUT_DIR, "timings.json");
export const RAW_VIDEO = path.join(OUT_DIR, "raw.webm");

const WIDTH = 1920;
const HEIGHT = 1080;
// Playwright's slowMo also delays every keystroke, so actions are paced explicitly instead.
const ACTION_PAUSE = 300;
// Per-key typing is slow on animated UIs while recording, so text goes in as 3-char chunks
// (short fields) or whole words (long text). It still reads as typing on video.
const CHUNK_DELAY = 60;
const WORD_DELAY = 110;
const GAP_AFTER_AUDIO = 0.6;
const OUTRO_TAIL = 1.5;
export const AI_TIMEOUT = 60000;
// How long an AI result stays up in the raw recording. The timeline trims the wait before it
// first, so a longer hold means less spinner and more answer in the final video.
const RESULT_HOLD = 5000;

// Playwright renders no cursor: draw a dot that follows the mouse plus a ripple on click.
const CURSOR_SCRIPT = `(() => {
  if (window.__demoCursor) return;
  window.__demoCursor = true;
  const install = () => {
    const style = document.createElement("style");
    style.textContent = \`
      #__demo-cursor { position: fixed; left: -100px; top: -100px; width: 22px; height: 22px;
        margin: -11px 0 0 -11px; border-radius: 50%; background: rgba(255,255,255,0.95);
        border: 3px solid #7c3aed; box-shadow: 0 0 0 5px rgba(124,58,237,0.28), 0 2px 10px rgba(0,0,0,0.5);
        z-index: 2147483647; pointer-events: none; transition: transform 0.1s ease; }
      #__demo-cursor.down { transform: scale(0.7); }
      .__demo-ripple { position: fixed; width: 18px; height: 18px; margin: -9px 0 0 -9px; border-radius: 50%;
        border: 3px solid #a78bfa; z-index: 2147483646; pointer-events: none;
        animation: __demo-ripple 0.6s ease-out forwards; }
      @keyframes __demo-ripple { from { transform: scale(1); opacity: 1; } to { transform: scale(5); opacity: 0; } }
      html { scroll-behavior: smooth; }
    \`;
    document.head.appendChild(style);
    const dot = document.createElement("div");
    dot.id = "__demo-cursor";
    document.body.appendChild(dot);
    // The screencast only sends frames when something repaints and can stall on a half-finished fade.
    // A 2px corner dot alternating between two near-identical colours keeps frames coming.
    const tick = document.createElement("div");
    tick.style.cssText = "position:fixed;left:0;bottom:0;width:2px;height:2px;z-index:2147483647;pointer-events:none";
    document.body.appendChild(tick);
    let odd = false;
    setInterval(() => {
      odd = !odd;
      tick.style.background = odd ? "rgb(11,12,18)" : "rgb(12,12,18)";
    }, 100);
    addEventListener("mousemove", (e) => { dot.style.left = e.clientX + "px"; dot.style.top = e.clientY + "px"; }, true);
    addEventListener("mousedown", (e) => {
      dot.classList.add("down");
      const r = document.createElement("div");
      r.className = "__demo-ripple";
      r.style.left = e.clientX + "px";
      r.style.top = e.clientY + "px";
      document.body.appendChild(r);
      setTimeout(() => r.remove(), 700);
    }, true);
    addEventListener("mouseup", () => dot.classList.remove("down"), true);
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", install);
  else install();
})();`;

// Full Chromium with GPU rasterization. The software-only headless shell renders blur/animation-heavy
// UIs at ~8 fps (choppy video, 2-3 s per click); the GPU path runs at ~55 fps.
async function launchBrowser() {
  const args = ["--enable-gpu", "--ignore-gpu-blocklist"];
  if (process.platform === "win32") args.push("--use-angle=d3d11");
  try {
    return await chromium.launch({ channel: "chromium", args });
  } catch (e) {
    log("record", `GPU Chromium unavailable (${e.message.split("\n")[0]}); using headless shell`);
    return chromium.launch();
  }
}

// Time of the first white frame in the raw video.
function findFlash() {
  const out = run(findTool("ffmpeg"), [
    "-hide_banner", "-loglevel", "error", "-t", "15", "-i", RAW_VIDEO,
    "-vf", "scale=160:-2,signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=-", "-f", "null", "-",
  ]);
  let t = 0;
  for (const line of out.split("\n")) {
    const time = line.match(/pts_time:([\d.]+)/);
    if (time) t = parseFloat(time[1]);
    const luma = line.match(/YAVG=([\d.]+)/);
    if (luma && parseFloat(luma[1]) > 190) return t;
  }
  throw new Error("Sync flash not found in the recording");
}

export async function record(config, durations, project) {
  const rawDir = path.join(OUT_DIR, "raw");
  fs.rmSync(rawDir, { recursive: true, force: true });

  const browser = await launchBrowser();
  const context = await browser.newContext({
    viewport: { width: WIDTH, height: HEIGHT },
    deviceScaleFactor: 1,
    recordVideo: { dir: rawDir, size: { width: WIDTH, height: HEIGHT } },
  });
  await context.addInitScript(CURSOR_SCRIPT);
  const page = await context.newPage();
  const t0 = Date.now(); // video time zero ~ page creation
  const now = () => (Date.now() - t0) / 1000;
  const warnings = [];
  page.on("dialog", (d) => d.accept().catch(() => {})); // accept alert()/confirm() so flows don't stall

  // ---- per-scene logs read by the timeline ---------------------------------
  let sceneWaits = [];
  let sceneHolds = [];
  let sceneSlow = [];

  // ---- helpers handed to project scenes -------------------------------------
  let mouse = { x: WIDTH / 2, y: HEIGHT / 2 };
  async function moveTo(locator) {
    await locator.waitFor({ state: "visible", timeout: 15000 });
    await locator.scrollIntoViewIfNeeded();
    const box = await locator.boundingBox();
    const x = box.x + box.width / 2;
    const y = box.y + box.height / 2;
    const dist = Math.hypot(x - mouse.x, y - mouse.y);
    await page.mouse.move(x, y, { steps: Math.max(5, Math.min(10, Math.round(dist / 80))) });
    mouse = { x, y };
  }
  // Slow steps are logged and handed to the timeline, which plays them faster in the final video.
  async function timed(label, fn) {
    const t = now();
    await fn();
    const d = now() - t;
    if (d > 1.0) sceneSlow.push({ from: t, to: now() });
    if (d > 1.5) log("record", `  slow step ${d.toFixed(1)}s: ${label}`);
  }
  async function click(locator) {
    await timed(`click ${locator}`, async () => {
      await moveTo(locator);
      await sleep(ACTION_PAUSE);
      await locator.click();
      await sleep(ACTION_PAUSE);
    });
  }
  async function type(locator, text) {
    await click(locator);
    await timed(`type "${text.slice(0, 24)}"`, async () => {
      await locator.fill(""); // forms are often prefilled (e.g. demo credentials)
      const short = text.length <= 32;
      for (const chunk of short ? text.match(/.{1,3}/g) : text.match(/\S+\s*/g)) {
        await page.keyboard.insertText(chunk);
        await sleep(short ? CHUNK_DELAY : WORD_DELAY);
      }
    });
  }
  // Click a navigation item and let the page-transition animation settle, so later locators
  // don't grab elements on the exiting page ("Element is not attached to the DOM").
  async function navigate(locator, settleMs = 700) {
    await click(locator);
    await sleep(settleMs);
  }
  async function upload(trigger, files) {
    const chooser = page.waitForEvent("filechooser");
    await click(trigger);
    await (await chooser).setFiles(files);
  }
  // Await something without failing the recording; failures become warnings in timings.json.
  async function soft(promise, what) {
    try {
      await promise;
      return true;
    } catch (e) {
      const msg = `${what}: ${e.message.split("\n")[0]}`;
      warnings.push(msg);
      log("record", `WARN ${msg}`);
      return false;
    }
  }
  // Wrap waits on AI/slow backends: the timeline cuts most of the wait from the video.
  async function aiWait(promise, what) {
    const from = now();
    const ok = await soft(promise, what);
    sceneWaits.push({ from, to: now() });
    return ok;
  }
  // Keep a result on screen; the timeline may shorten this hold (to >= 2.5 s) if the scene runs long.
  async function holdResult(ms = RESULT_HOLD) {
    sceneHolds.push({ from: now() });
    await sleep(ms);
  }
  async function scrollIntoView(locator) {
    await locator.evaluate((el) => el.scrollIntoView({ behavior: "smooth", block: "center" }));
    await sleep(900);
  }
  async function showCard(opts) {
    await page.evaluate((html) => {
      const el = document.createElement("div");
      el.id = "__demo-card";
      el.style.cssText = `position:fixed;inset:0;z-index:2147483600;display:flex;flex-direction:column;
        align-items:center;justify-content:center;font-family:Inter,"Segoe UI",system-ui,sans-serif;
        overflow:hidden;background:#0b0920;opacity:0;transition:opacity 0.6s ease`;
      el.innerHTML = html;
      document.body.appendChild(el);
      const cursor = document.getElementById("__demo-cursor");
      if (cursor) cursor.style.visibility = "hidden";
      requestAnimationFrame(() => requestAnimationFrame(() => (el.style.opacity = "1")));
    }, cardHtml({ brand: config.brand, ...opts }));
    await sleep(600);
  }
  async function hideCard() {
    const had = await page.evaluate(() => {
      const el = document.getElementById("__demo-card");
      if (!el) return false;
      el.style.opacity = "0";
      setTimeout(() => el.remove(), 700);
      const cursor = document.getElementById("__demo-cursor");
      if (cursor) cursor.style.visibility = "visible";
      return true;
    });
    if (had) await sleep(700);
  }

  const outline = createOutline(page, sleep);
  let sceneStart = 0;
  let words = [];
  let wordIndex = 0;
  // Seconds of AI waiting in this scene that the timeline will cut.
  const cutTime = () => sceneWaits.reduce((n, w) => n + Math.max(0, w.to - w.from - KEEP_BEFORE_CUT - KEEP_AFTER_CUT), 0);
  // Wait until the voice says `word` (next occurrence in this scene). The AI waits the timeline
  // cuts are subtracted, so this is the moment as seen in the final video.
  async function at(word, lead = 0.15) {
    const clean = (s) => s.toLowerCase().replace(/[^a-z0-9-]/g, "");
    const i = words.findIndex((w, n) => n >= wordIndex && clean(w.word) === clean(word));
    if (i < 0) throw new Error(`"${word}" is not in the narration after word ${wordIndex}`);
    wordIndex = i + 1;
    const wait = words[i].t - lead - (now() - sceneStart - cutTime());
    if (wait > 0) await sleep(wait * 1000);
    else if (wait < -0.4) log("record", `  late by ${(-wait).toFixed(1)}s at "${word}"`);
  }

  const h = {
    outline: outline.show, clearOutline: outline.clear, at,
    page, context, config, sleep, log,
    moveTo, click, type, navigate, upload, soft, aiWait, holdResult, scrollIntoView, showCard, hideCard,
    AI_TIMEOUT,
  };

  // Default intro/outro cards from scenes.json; a project can override either scene.
  const defaults = {
    async intro() {
      await showCard(config.intro ?? {});
      await page.evaluate(() => document.getElementById("__demo-cover")?.remove());
    },
    async outro() {
      await showCard({
        eyebrow: "Thanks for watching",
        pillsLabel: "Built with",
        pills: config.techStack ?? [],
        footer: config.githubUrl,
        ...(config.outro ?? {}),
      });
    },
  };
  const scenes = { ...defaults, ...project.scenes(h) };

  // ---- run ----------------------------------------------------------------
  const timings = [];
  let flashAt = 0;
  try {
    // Pre-roll (trimmed): load the start page behind a dark cover so the intro card animates in on camera.
    await page.goto(project.startUrl ?? project.baseUrl, { waitUntil: "networkidle" });
    await page.evaluate(() => {
      const cover = document.createElement("div");
      cover.id = "__demo-cover";
      cover.style.cssText = "position:fixed;inset:0;z-index:2147483500;background:#0b0920";
      document.body.appendChild(cover);
    });
    await sleep(500);
    // Sync mark (in the trimmed pre-roll): a white flash whose frame is looked up in the video afterwards.
    await page.evaluate(() => new Promise((done) => {
      document.getElementById("__demo-cover").style.background = "#fff";
      requestAnimationFrame(() => requestAnimationFrame(done));
    }));
    flashAt = now();
    await sleep(400);
    await page.evaluate(() => { document.getElementById("__demo-cover").style.background = "#0b0920"; });
    await sleep(600);

    for (const [i, scene] of config.scenes.entries()) {
      const fn = scenes[scene.id];
      if (!fn) throw new Error(`No actions for scene "${scene.id}" in project.mjs`);
      const audio = durations[scene.id];
      const start = now();
      log("record", `${scene.id.padEnd(12)} start ${start.toFixed(2)}s (audio ${audio.toFixed(2)}s)`);
      sceneWaits = [];
      sceneHolds = [];
      sceneSlow = [];
      sceneStart = start;
      words = readJson(wordsFile(scene.id));
      wordIndex = 0;
      if (i === 1) await hideCard(); // reveal the app after the intro card
      await fn(h);
      const actionsEnd = now();
      // Narration drives timing: never end a scene before its clip (plus a short gap) has played.
      const tail = scene.id === "outro" ? OUTRO_TAIL : GAP_AFTER_AUDIO;
      const wait = start + audio + tail + cutTime() - now();
      if (wait > 0) await sleep(wait * 1000);
      await outline.clear();
      timings.push({ id: scene.id, start, actionsEnd, end: now(), audio, waits: sceneWaits, holds: sceneHolds, slow: sceneSlow });
    }
  } catch (err) {
    await page.screenshot({ path: path.join(OUT_DIR, "error.png") }).catch(() => {});
    log("record", `failed; screenshot at ${path.join(OUT_DIR, "error.png")}`);
    throw err;
  } finally {
    await project.afterRecord?.().catch(() => {});
    await context.close(); // flushes the video
    await browser.close();
  }

  fs.copyFileSync(await page.video().path(), RAW_VIDEO);
  fs.rmSync(rawDir, { recursive: true, force: true });
  // The video file starts later than page creation: shift the log onto the video's own clock.
  const offset = flashAt - findFlash();
  log("record", `video clock is ${offset.toFixed(2)}s behind the log; corrected`);
  for (const t of timings) {
    for (const k of ["start", "actionsEnd", "end"]) t[k] -= offset;
    for (const span of [...t.waits, ...t.holds, ...t.slow]) {
      span.from -= offset;
      if (span.to !== undefined) span.to -= offset;
    }
  }
  writeJson(TIMINGS_FILE, { video: path.basename(RAW_VIDEO), recordedAt: new Date().toISOString(), scenes: timings, warnings });
  log("record", `video saved, ${timings.at(-1).end.toFixed(1)}s, ${warnings.length} warning(s)`);
  return { timings, warnings };
}
