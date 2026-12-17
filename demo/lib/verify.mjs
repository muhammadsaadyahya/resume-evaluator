import fs from "node:fs";
import path from "node:path";
import { FINAL_VIDEO, PREVIEW_GIF } from "./assemble.mjs";
import { OUT_DIR, findTool, log, probeDuration, readJson, run, writeJson } from "./util.mjs";
import { wordsFile } from "./tts.mjs";

const MAX_SILENCE = 2.0;

// Storyboard moment: shortly after the word given as "frameAt" in scenes.json, else mid-narration.
function frameTime(config, t) {
  const word = config.scenes.find((s) => s.id === t.id)?.frameAt;
  const hit = word && readJson(wordsFile(t.id)).find((w) => w.word.toLowerCase().startsWith(word.toLowerCase()));
  return hit ? hit.t + 0.5 : t.audio * 0.5;
}

// Checks: narration never runs into the next scene, no silent stretch > 2 s,
// plus a storyboard frame per scene for a visual check of subtitles, cursor and content.
export function verify(config, timings, trimStart) {
  const issues = [];
  const gaps = [];
  timings.forEach((t, i) => {
    const audioEnd = t.start + t.audio;
    const nextStart = i + 1 < timings.length ? timings[i + 1].start : t.end;
    const silence = nextStart - audioEnd;
    gaps.push({ scene: t.id, audio: +t.audio.toFixed(2), sceneLength: +(nextStart - t.start).toFixed(2), silenceAfter: +silence.toFixed(2) });
    if (silence < 0) issues.push(`"${t.id}" narration overlaps the next scene by ${(-silence).toFixed(2)}s`);
    if (silence > MAX_SILENCE) issues.push(`"${t.id}" has ${silence.toFixed(2)}s of silence after its narration`);
  });

  // Storyboard: one frame per scene, mid-narration (so a subtitle is on screen), for quick review.
  const ffmpeg = findTool("ffmpeg");
  const boardDir = path.join(OUT_DIR, "storyboard");
  fs.rmSync(boardDir, { recursive: true, force: true });
  fs.mkdirSync(boardDir, { recursive: true });
  const frames = timings.map((t, i) => {
    const at = t.start - trimStart + frameTime(config, t);
    const file = path.join(boardDir, `${String(i + 1).padStart(2, "0")}-${t.id}.png`);
    run(ffmpeg, ["-y", "-hide_banner", "-loglevel", "error", "-ss", at.toFixed(2), "-i", FINAL_VIDEO, "-frames:v", "1", file]);
    return path.relative(OUT_DIR, file);
  });

  const report = {
    duration: +probeDuration(FINAL_VIDEO).toFixed(2),
    sizeMB: +(fs.statSync(FINAL_VIDEO).size / 1048576).toFixed(2),
    gifMB: fs.existsSync(PREVIEW_GIF) ? +(fs.statSync(PREVIEW_GIF).size / 1048576).toFixed(2) : null,
    scenes: gaps,
    issues,
    frames,
  };
  writeJson(path.join(OUT_DIR, "report.json"), report);

  console.table(gaps);
  log("verify", `demo.mp4: ${report.duration}s, ${report.sizeMB} MB; preview.gif: ${report.gifMB} MB`);
  log("verify", issues.length ? `${issues.length} issue(s):\n  - ${issues.join("\n  - ")}` : "timing OK: no overlaps, no silence > 2s");
  log("verify", `storyboard: ${frames.length} frames in out/storyboard/`);
  return report;
}
