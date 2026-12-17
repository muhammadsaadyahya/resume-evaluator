// The screencast sometimes delivers frames out of order: the picture jumps ahead and then back (A B A).
// Finds those stray frames so the export can drop them and hold the previous frame instead.
import { spawnSync } from "node:child_process";

const W = 320;
const H = 180;

// inputs/filter: ffmpeg arguments producing the edited video as [vcat]. Returns output frame numbers.
export function findStrayFrames(ffmpeg, inputs, filter, cwd) {
  const r = spawnSync(ffmpeg, [
    "-loglevel", "error", ...inputs,
    "-filter_complex", `${filter};[vcat]fps=25,scale=${W}:${H}:flags=area,format=gray[small]`,
    "-map", "[small]", "-f", "rawvideo", "-",
  ], { cwd, maxBuffer: 2 ** 30 });
  if (r.status !== 0) throw new Error(`flicker scan failed: ${r.stderr}`);
  const px = r.stdout;
  const size = W * H;
  const shown = Array.from({ length: Math.floor(px.length / size) }, (_, i) => i); // frame shown at each position
  const diff = (a, b) => {
    if (a === b) return 0;
    let sum = 0;
    for (let i = 0; i < size; i++) sum += Math.abs(px[a * size + i] - px[b * size + i]);
    return sum / size;
  };
  const stray = new Set();
  for (let pass = 0, found = true; found && pass < 10; pass++) {
    found = false;
    for (let i = 1; i < shown.length - 1; i++) {
      const before = diff(shown[i - 1], shown[i]);
      const after = diff(shown[i], shown[i + 1]);
      if (before < 0.25 || after < 0.25) continue;
      const around = diff(shown[i - 1], shown[i + 1]);
      if (around < 0.6 * Math.max(before, after) && around < Math.min(before, after)) {
        stray.add(i);
        shown[i] = shown[i - 1];
        found = true;
      }
    }
  }
  return [...stray].sort((a, b) => a - b);
}
