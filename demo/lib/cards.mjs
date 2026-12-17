// Title / end cards: glass pills, glow orbs, gradient wordmark, staggered fade-in.
// Content sits above centre so the bottom band stays free for subtitles.
// Brand comes from scenes.json: { name, mark?: "<svg…>" | "emoji", colors?: [from, mid, to] }.

const SPARKLE_SVG = `<svg width="64" height="64" viewBox="0 0 24 24" fill="white"><path d="M12 2l1.9 5.6L19.5 9.5l-5.6 1.9L12 17l-1.9-5.6L4.5 9.5l5.6-1.9z"/><path d="M19 14l.9 2.6 2.6.9-2.6.9L19 21l-.9-2.6-2.6-.9 2.6-.9z" opacity=".85"/><path d="M5 15l.6 1.6 1.6.6-1.6.6L5 19.4l-.6-1.6-1.6-.6 1.6-.6z" opacity=".7"/></svg>`;
const GITHUB_SVG = `<svg width="34" height="34" viewBox="0 0 16 16" fill="#e2e8f0"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/></svg>`;

export function cardHtml({ brand = {}, eyebrow = "", tagline = "", pills = [], pillsLabel = "", footer = "" }) {
  const name = brand.name ?? "My App";
  const [c1, c2, c3] = brand.colors ?? ["#a5b4fc", "#c084fc", "#f472b6"];
  const mark = brand.mark
    ? brand.mark.trim().startsWith("<") ? brand.mark : `<span style="font-size:64px">${brand.mark}</span>`
    : SPARKLE_SVG;
  const pillHtml = pills
    .map((p, i) => `<span class="dc-pill" style="animation-delay:${0.55 + i * 0.08}s"><i></i>${p}</span>`)
    .join("");
  return `
    <style>
      #__demo-card .dc-orb { position:absolute; border-radius:50%; filter:blur(110px); opacity:.55; }
      #__demo-card .dc-grid { position:absolute; inset:0; opacity:.35;
        background-image:linear-gradient(rgba(255,255,255,.05) 1px,transparent 1px),
          linear-gradient(90deg,rgba(255,255,255,.05) 1px,transparent 1px);
        background-size:64px 64px; mask-image:radial-gradient(ellipse at center,#000 20%,transparent 70%); }
      #__demo-card .dc-in { opacity:0; animation:dc-up .8s cubic-bezier(.2,.8,.2,1) forwards; }
      #__demo-card .dc-mark { width:132px; height:132px; border-radius:36px; display:flex; align-items:center;
        justify-content:center; background:linear-gradient(135deg,${c1} 0%,${c2} 100%);
        box-shadow:0 20px 60px ${c2}88, inset 0 1px 0 rgba(255,255,255,.35); }
      /* line-height + bottom padding keep descenders (g, y, p) inside the gradient text clip */
      #__demo-card .dc-title { font-size:150px; font-weight:800; letter-spacing:-4px; line-height:1.15;
        padding:0 12px 18px; margin-bottom:-18px;
        background:linear-gradient(135deg,${c1} 0%,${c2} 50%,${c3} 100%);
        -webkit-background-clip:text; background-clip:text; color:transparent; }
      #__demo-card .dc-pill { display:inline-flex; align-items:center; gap:12px; padding:14px 26px; border-radius:16px;
        background:rgba(255,255,255,.06); border:1px solid rgba(255,255,255,.14); backdrop-filter:blur(12px);
        font-size:25px; font-weight:500; color:#e2e8f0; opacity:0; animation:dc-up .7s ease forwards; }
      #__demo-card .dc-pill i { width:10px; height:10px; border-radius:50%;
        background:linear-gradient(135deg,${c1},${c3}); box-shadow:0 0 12px ${c2}; }
      @keyframes dc-up { from { opacity:0; transform:translateY(24px); } to { opacity:1; transform:none; } }
    </style>
    <div class="dc-grid"></div>
    <div class="dc-orb" style="width:760px;height:760px;background:${c2};top:-260px;left:-160px;opacity:.45"></div>
    <div class="dc-orb" style="width:640px;height:640px;background:${c3};bottom:-300px;right:-120px;opacity:.3"></div>
    <div class="dc-orb" style="width:520px;height:520px;background:#2563eb;top:30%;right:22%;opacity:.22"></div>
    <div style="position:relative;display:flex;flex-direction:column;align-items:center;margin-top:-150px">
      <div class="dc-in dc-mark" style="animation-delay:.05s">${mark}</div>
      ${eyebrow ? `<div class="dc-in" style="animation-delay:.15s;margin-top:34px;font-size:24px;font-weight:600;letter-spacing:7px;
        text-transform:uppercase;color:${c2}">${eyebrow}</div>` : ""}
      <div class="dc-in dc-title" style="animation-delay:.25s;margin-top:14px">${name}</div>
      ${tagline ? `<div class="dc-in" style="animation-delay:.38s;margin-top:22px;font-size:40px;color:#cbd5e1">${tagline}</div>` : ""}
      ${pillsLabel ? `<div class="dc-in" style="animation-delay:.5s;margin-top:46px;font-size:22px;letter-spacing:4px;text-transform:uppercase;color:#94a3b8">${pillsLabel}</div>` : ""}
      <div style="display:flex;gap:14px;flex-wrap:wrap;justify-content:center;max-width:1500px;margin-top:${pillsLabel ? 18 : 48}px">${pillHtml}</div>
      ${footer ? `<div class="dc-in" style="animation-delay:1.1s;margin-top:44px;display:flex;align-items:center;gap:16px;
        padding:16px 30px;border-radius:999px;background:rgba(15,12,41,.6);border:1px solid ${c2}77;
        font-size:32px;color:#e2e8f0;font-family:Consolas,'Cascadia Mono',monospace">${GITHUB_SVG}${footer}</div>` : ""}
    </div>`;
}
