// Demo of Resume Evaluator: same start command as run.bat, the app's real results, made-up CVs only.
import fs from "node:fs";
import path from "node:path";
import { FIXTURES_DIR, OUT_DIR, ROOT_DIR, isPortOpen, killProcess, log, startProcess, waitForPort, writeJson } from "./lib/util.mjs";

export const baseUrl = "http://127.0.0.1:8000";
const MODEL = "openai/gpt-oss-120b"; // the model evals/results.md was measured with
const EVALUATION_TIMEOUT = 280000; // three candidates, one at a time, with the app's own pauses

// Neutral file names: the originals give away the expected answer.
const CVS = {
  "Arjun Nair.txt": "web_frontend.txt",
  "Sneha Kulkarni.txt": "ai_fresher_partial.txt",
  "Rohan Mehta.txt": "ai_fresher_strong.txt",
};

export async function startServers() {
  if (await isPortOpen(8000)) throw new Error("Port 8000 is in use. Close the running app first.");
  log("servers", `starting the app on :8000 with ${MODEL}`);
  const app = startProcess("app", path.join(ROOT_DIR, ".venv", "Scripts", "python.exe"),
    ["-m", "uvicorn", "app.main:app", "--app-dir", "backend", "--port", "8000"], {
      cwd: ROOT_DIR,
      // Process env wins over .env, which is left alone. ca.pem is written by the voice step.
      env: { ...process.env, GROQ_MODEL: MODEL, SSL_CERT_FILE: path.join(OUT_DIR, "ca.pem") },
    });
  try {
    await waitForPort(8000, 60000, "App");
  } catch (e) {
    killProcess(app);
    throw e;
  }
  return () => killProcess(app);
}

export async function prepare() {
  fs.rmSync(FIXTURES_DIR, { recursive: true, force: true });
  fs.mkdirSync(FIXTURES_DIR, { recursive: true });
  for (const [name, source] of Object.entries(CVS)) {
    fs.copyFileSync(path.join(ROOT_DIR, "evals", "cvs", source), path.join(FIXTURES_DIR, name));
  }
}

const statCard = `
  <style>
    #__demo-card .st { text-align:center; width:560px; }
    #__demo-card .st b { display:inline-block; font-size:190px; line-height:1; font-weight:800; letter-spacing:-6px; padding:0 14px 0 6px; }
    #__demo-card .st p { margin:26px 0 0; font-size:34px; color:#cbd5e1; }
  </style>
  <div style="margin-top:-130px;display:flex;flex-direction:column;align-items:center">
    <div style="font-size:46px;font-weight:700;color:#f1f5f9;margin-bottom:80px">How often the better candidate ranks first</div>
    <div style="display:flex;gap:120px">
      <div class="st"><b id="stat-app" style="color:#34d399">96%</b><p>Resume Evaluator</p></div>
      <div class="st"><b id="stat-keyword" style="color:#94a3b8">75%</b><p>Simple keyword matching</p></div>
    </div>
    <div style="margin-top:74px;font-size:26px;color:#94a3b8">The project's own test: 15 made-up cases, run 10 Dec 2026</div>
  </div>`;

export function scenes(h) {
  const { page } = h;
  const cards = page.locator("#results .card");
  const card = (name) => cards.filter({ has: page.locator("h3", { hasText: name }) });
  // Scroll so an element's top sits at `top` px, clear of the header above and the subtitles below.
  const scrollTo = async (loc, top) => {
    await loc.evaluate((el, y) => window.scrollBy({ top: el.getBoundingClientRect().top - y, behavior: "smooth" }), top);
    await h.sleep(800);
  };

  return {
    async job() {
      const model = await page.locator("#status-text").textContent();
      if (!model.includes(MODEL)) throw new Error(`The app is running ${model}, expected ${MODEL}`);
      await h.click(page.locator("#sample-trigger"));
      await h.click(page.locator(".menu-item", { hasText: "Junior AI Engineer" }));
      await h.at("Click", 1.2);
      await h.click(page.locator("#parse-job-btn"));
      const ok = await h.aiWait(page.locator("#job-view").waitFor({ timeout: 90000 }), "job analysis");
      if (!ok) throw new Error("Job analysis failed");
      await h.at("required", 0.5);
      await h.outline(page.locator("#job-required"));
    },

    async evaluate() {
      await h.clearOutline();
      await scrollTo(page.locator("#dropzone"), 330);
      await h.at("three", 0.8);
      await h.upload(page.locator("#dropzone"), Object.keys(CVS).map((n) => path.join(FIXTURES_DIR, n)));
      await h.at("click", 0.3);
      await h.click(page.locator("#evaluate-btn"));
      const ok = await h.aiWait(page.getByText("Evaluation complete").waitFor({ timeout: EVALUATION_TIMEOUT }), "evaluation");
      if (!ok) throw new Error("Evaluation failed");

      // The narration makes claims about these results: stop if the real ones don't support them.
      const results = await cards.evaluateAll((els) => els.map((el) => ({
        name: el.querySelector("h3").textContent.trim(),
        score: el.querySelector(".ring").textContent.trim(),
        missing: [...el.querySelectorAll(".chip.bad")].map((c) => c.textContent.trim()),
      })));
      writeJson(path.join(OUT_DIR, "results.json"), results);
      for (const r of results) log("results", `${r.name} ${r.score} missing: ${r.missing.join(", ") || "none"}`);
      const arjun = results.find((r) => r.name === "Arjun Nair");
      const lacks = (skill) => arjun?.missing.some((m) => m.includes(skill));
      if (results.length !== 3 || results[0].name !== "Rohan Mehta" || results[2] !== arjun || !lacks("Python") || !lacks("SQL")) {
        throw new Error("The results don't match the narration; see out/results.json");
      }
      await scrollTo(cards.first(), 100);
    },

    async ranking() {
      await h.at("ranking");
      await h.outline(cards, 6);
      await h.at("Rohan", 0.35);
      await h.outline(cards.first().locator(".ring"), 8);
    },

    async evidence() {
      await h.clearOutline();
      await h.click(card("Rohan Mehta").locator("[data-open]"));
      const row = page.locator("#drawer .evidence > div").filter({ has: page.locator(".chip", { hasText: /^\W*SQL\W*$/ }) }).first();
      await row.waitFor({ timeout: 5000 });
      await h.scrollIntoView(row);
      await h.at("skill");
      await h.outline(row.locator(".chip").first(), 5);
      await h.at("exact", 0.35);
      await h.outline(row.locator(":scope > :not(.chip)"), 5);
      await h.at("removed", -0.3);
      await h.clearOutline();
    },

    async missing() {
      await h.click(page.locator("#drawer-close"));
      await scrollTo(card("Arjun Nair"), 400);
      await h.at("missing");
      await h.outline(card("Arjun Nair").locator(".chip.bad"), 7);
    },

    async result() {
      await h.clearOutline();
      await page.evaluate((html) => {
        const el = document.createElement("div");
        el.id = "__demo-card";
        el.style.cssText = `position:fixed;inset:0;z-index:2147483600;display:flex;align-items:center;justify-content:center;
          font-family:Inter,"Segoe UI",system-ui,sans-serif;opacity:0;transition:opacity .5s ease;
          background:radial-gradient(circle at 8% 0%,#2b2352 0%,transparent 42%),radial-gradient(circle at 95% 100%,#10382f 0%,transparent 40%),#0b0920`;
        el.innerHTML = html;
        document.body.appendChild(el);
        document.getElementById("__demo-cursor").style.visibility = "hidden";
        requestAnimationFrame(() => requestAnimationFrame(() => (el.style.opacity = "1")));
      }, statCard);
      await h.sleep(600);
      await h.at("ninety-six");
      await h.outline(page.locator("#stat-app"), 14);
      await h.at("Simple", 0.2);
      await h.clearOutline();
      await h.at("seventy-five");
      await h.outline(page.locator("#stat-keyword"), 14);
    },
  };
}
