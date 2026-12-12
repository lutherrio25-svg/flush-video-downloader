// make.js — full brand kit "Flush Video Downloader", direction C (F cream + orange down-arrow on ink).
// Satu sumber geometri; tiap deliverable satu HTML/SVG -> PNG via headless Edge.
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const DIR = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(DIR, '..');
const P = { ink: '#14141a', panel: '#1d1d26', orange: '#e04a1f', orange2: '#ff7a4d', cream: '#f5f1ea', white: '#ffffff' };
const px = (n) => String(n).replace(/\\/g, '/');

// ---------- MARKS (own grid per size band) ----------
function bigMark(s, tile = true, edge = '') { // viewBox 512
  const bg = tile ? `<rect width="512" height="512" rx="112" fill="${P.ink}"/>${edge ? `<rect x="4" y="4" width="504" height="504" rx="110" fill="none" stroke="${edge}" stroke-width="7"/>` : ''}` : '';
  return `<svg width="${s}" height="${s}" viewBox="0 0 512 512" xmlns="http://www.w3.org/2000/svg">${bg}
  <g fill="${P.cream}">
    <rect x="140" y="132" width="205" height="64" rx="10"/>
    <rect x="140" y="258" width="165" height="60" rx="10"/>
    <rect x="140" y="132" width="64" height="248" rx="10"/>
  </g>
  <g fill="${P.orange}">
    <rect x="338" y="306" width="34" height="66"/>
    <path d="M300 368 L410 368 L355 442 Z"/>
  </g></svg>`;
}
function midMark(s) { // viewBox 64
  return `<svg width="${s}" height="${s}" viewBox="0 0 64 64" xmlns="http://www.w3.org/2000/svg">
  <rect width="64" height="64" rx="14" fill="${P.ink}"/>
  <g fill="${P.cream}">
    <rect x="18" y="14" width="28" height="10" rx="2"/>
    <rect x="18" y="32" width="22" height="10" rx="2"/>
    <rect x="18" y="14" width="10" height="36" rx="2"/>
  </g>
  <g fill="${P.orange}">
    <rect x="44" y="33" width="8" height="12"/>
    <path d="M36 44 L60 44 L48 57 Z"/>
  </g></svg>`;
}
function tinyMark(s) { // viewBox 16 — 16px SIMPLIFIED to a bold download arrow (legible); full F+arrow from 32px up
  return `<svg width="${s}" height="${s}" viewBox="0 0 16 16" xmlns="http://www.w3.org/2000/svg">
  <rect width="16" height="16" rx="3.5" fill="${P.ink}"/>
  <path fill="${P.orange}" d="M6.2 2.6 L9.8 2.6 L9.8 8.4 L13 8.4 L8 13.6 L3 8.4 L6.2 8.4 Z"/></svg>`;
}

// ---------- render helpers ----------
const browser = [
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
].find(f => fs.existsSync(f));
if (!browser) throw new Error('Edge/Chrome tidak ditemukan');
const fileUrl = (abs) => { const [d, ...s] = px(abs).split('/'); return `file:///${d}/${s.map(encodeURIComponent).join('/')}`; };

function shot(srcPath, outName, w, h, transparent = false) {
  const out = path.join(ROOT, outName);
  try { fs.unlinkSync(out); } catch {}
  const args = ['--headless=new', '--disable-gpu', '--hide-scrollbars',
    `--user-data-dir=${path.join(os.tmpdir(), 'k-' + process.pid + '-' + outName)}`,
    '--no-first-run', '--no-default-browser-check', '--force-device-scale-factor=1',
    '--virtual-time-budget=4000', `--window-size=${w},${h}`,
    `--screenshot=${px(out)}`];
  if (transparent) args.push('--default-background-color=00000000');
  args.push(fileUrl(srcPath));
  execFileSync(browser, args);
  if (!fs.existsSync(out)) throw new Error('render gagal: ' + outName);
  console.log('  ✓', outName, fs.statSync(out).size + 'B');
}

function htmlPage(name, body, extraCss = '') {
  const f = path.join(ROOT, name + '.html');
  fs.writeFileSync(f, `<!doctype html><html><head><meta charset="utf-8"><style>
  *{box-sizing:border-box} body{margin:0;font-family:"Segoe UI",system-ui,sans-serif}
  ${extraCss}</style></head><body>${body}</body></html>`);
  return f;
}

// ---------- 1. icon png (transparent corners) ----------
function svgFile(name, svg) { const f = path.join(ROOT, name + '.svg'); fs.writeFileSync(f, svg); return f; }
console.log('icons:');
shot(svgFile('tmp-i16', tinyMark(16)), 'icon16.png', 16, 16, true);
shot(svgFile('tmp-i32', midMark(32)), 'icon32.png', 32, 32, true);
shot(svgFile('tmp-i48', midMark(48)), 'icon48.png', 48, 48, true);
shot(svgFile('tmp-i128', bigMark(128)), 'icon128.png', 128, 128, true);

// ---------- 2. mark-1024 + svg sources ----------
console.log('mark:');
fs.writeFileSync(path.join(ROOT, 'mark.svg'), bigMark(1024));
fs.writeFileSync(path.join(ROOT, 'mark-small.svg'), tinyMark(512));
shot(svgFile('tmp-m1024', bigMark(1024)), 'mark-1024.png', 1024, 1024, true);

// ---------- 3. avatar 800 (circular-safe) ----------
console.log('avatar:');
{
  const glyph = bigMark(560, false); // no tile, inside the circle
  const body = `<div style="width:800px;height:800px;background:${P.ink};border-radius:50%;display:flex;align-items:center;justify-content:center">
    <div style="width:600px;height:600px;display:flex;align-items:center;justify-content:center">${glyph}</div></div>`;
  shot(htmlPage('tmp-avatar', body, 'body{background:#fff}'), 'avatar-800.png', 800, 800, false);
}

// ---------- 4. lockups ----------
console.log('lockups:');
function lockup(bg, fg, sub, file, edge = '') {
  const mark = bigMark(190, true, edge);
  const body = `<div style="width:1100px;height:360px;background:${bg};display:flex;align-items:center;gap:44px;padding:0 70px">
    <div style="width:190px;height:190px">${mark}</div>
    <div>
      <div style="font-size:132px;font-weight:800;letter-spacing:-0.03em;line-height:0.9;color:${fg}">Flush</div>
      <div style="font-size:26px;font-weight:600;letter-spacing:0.42em;color:${sub};margin-top:14px">VIDEO DOWNLOADER</div>
    </div></div>`;
  shot(htmlPage('tmp-' + file, body), file + '.png', 1100, 360, false);
}
lockup(P.ink, P.cream, P.orange2, 'lockup-dark', '#2f2f3b');
lockup(P.white, P.ink, P.orange, 'lockup-light');

// ---------- 5. promo tiles ----------
console.log('promo:');
{ // small 440x280
  const body = `<div style="width:440px;height:280px;background:${P.ink};display:flex;flex-direction:column;align-items:center;justify-content:center;gap:16px">
    <div style="width:128px;height:128px">${bigMark(128)}</div>
    <div style="font-size:46px;font-weight:800;letter-spacing:-0.03em;color:${P.cream}">Flush</div>
    <div style="font-size:15px;font-weight:600;letter-spacing:0.34em;color:${P.orange2}">VIDEO DOWNLOADER</div></div>`;
  shot(htmlPage('tmp-sp', body), 'small-promo-440x280.png', 440, 280, false);
}
{ // marquee 1400x560
  const body = `<div style="width:1400px;height:560px;background:linear-gradient(135deg,#14141a 60%,#1d1d26);display:flex;align-items:center;justify-content:center;gap:64px;padding:0 110px">
    <div style="width:290px;height:290px;flex:0 0 auto">${bigMark(290)}</div>
    <div style="flex:0 0 auto">
      <div style="font-size:190px;font-weight:800;letter-spacing:-0.04em;line-height:0.88;color:${P.cream}">Flush</div>
      <div style="font-size:34px;font-weight:600;letter-spacing:0.4em;color:${P.orange2};margin-top:20px">VIDEO DOWNLOADER</div>
      <div style="margin-top:34px"><span style="display:inline-block;background:${P.orange};color:#fff;font-size:26px;font-weight:700;padding:12px 28px;border-radius:40px">Detect · Grab · Done</span></div>
    </div></div>`;
  shot(htmlPage('tmp-mq', body), 'marquee-1400x560.png', 1400, 560, false);
}

// ---------- 6. brand sheet ----------
console.log('sheet:');
{
  const sw = (c, n) => `<div style="flex:1"><div style="height:78px;border-radius:10px;background:${c};border:1px solid #2c2c38"></div><div style="font-size:13px;color:#8b8794;margin-top:6px">${n}<br><span style="font-family:ui-monospace,monospace;color:#c9c5d0">${c}</span></div></div>`;
  const body = `<div style="width:1240px;height:1000px;background:${P.cream};padding:46px 56px;color:${P.ink}">
    <div style="display:flex;align-items:center;gap:20px">
      <div style="width:64px;height:64px">${bigMark(64)}</div>
      <div><div style="font-size:40px;font-weight:800;letter-spacing:-0.02em">Flush — Brand Sheet</div>
      <div style="font-size:15px;color:#6b6773">Video Downloader · browser extension · v1</div></div>
    </div>
    <div style="display:flex;gap:26px;margin-top:34px">
      <div style="background:${P.ink};border-radius:18px;padding:34px;display:flex;flex-direction:column;align-items:center;gap:18px;width:360px">
        <div style="width:230px;height:230px">${bigMark(230)}</div>
        <div style="font-size:14px;color:${P.cream};letter-spacing:0.2em">PRIMARY MARK</div>
      </div>
      <div style="flex:1;display:flex;flex-direction:column;gap:18px">
        <div style="background:#fff;border:1px solid #e2ddd2;border-radius:16px;padding:22px;display:flex;align-items:center;gap:26px">
          <div style="width:88px;height:88px">${bigMark(88)}</div>
          <div style="font-size:64px;font-weight:800;letter-spacing:-0.03em">Flush</div></div>
        <div style="background:${P.ink};border-radius:16px;padding:22px;display:flex;align-items:center;gap:26px">
          <div style="width:88px;height:88px">${bigMark(88, true, '#2f2f3b')}</div>
          <div style="font-size:64px;font-weight:800;letter-spacing:-0.03em;color:${P.cream}">Flush</div></div>
        <div style="background:#fff;border:1px solid #e2ddd2;border-radius:16px;padding:18px 22px">
          <div style="display:flex;align-items:flex-end;gap:26px">
            ${[[128, bigMark(128)], [64, midMark(64)], [48, midMark(48)], [32, midMark(32)], [16, tinyMark(16)]]
              .map(([n, s]) => `<div style="text-align:center"><div style="width:${n}px;height:${n}px">${s}</div><div style="font-size:11px;color:#6b6773;margin-top:6px">${n}</div></div>`).join('')}
          </div>
          <div style="font-size:12px;color:#6b6773;margin-top:10px">Toolbar · favicon · store sizes</div>
          <div style="display:flex;align-items:center;gap:10px;margin-top:10px">
            <img src="icon16.png" width="48" height="48" style="image-rendering:pixelated;border-radius:8px">
            <span style="font-size:11px;color:#8b8794">16px actual (×3) — simplified arrow</span>
          </div></div>
      </div>
    </div>
    <div style="display:flex;gap:16px;margin-top:30px">
      ${sw(P.ink, 'Ink / tile')}${sw(P.orange, 'Flush orange')}${sw(P.orange2, 'Orange light')}${sw(P.cream, 'Cream / surface')}${sw(P.white, 'White')}
    </div>
    <div style="margin-top:26px;font-size:14px;color:#4a4653;line-height:1.5">
      Mark = monogram <b style="color:${P.ink}">F</b> (cream) + downward <b style="color:${P.orange}">download arrow</b> (orange) on ink tile.
      Geometry is one module (brand/source/make.js); 16px is drawn on its own grid, not scaled.</div>
  </div>`;
  shot(htmlPage('tmp-sheet', body, 'body{background:#fff}'), 'brand-sheet.png', 1240, 1000, false);
}

// ---------- 7. icon contact sheet (verify) ----------
console.log('contact:');
{
  const row = (bg, col) => `<div style="display:flex;align-items:flex-end;gap:30px;background:${bg};padding:26px 30px;border-radius:12px">${
    [[128, bigMark(128)], [64, midMark(64)], [48, midMark(48)], [32, midMark(32)], [16, tinyMark(16)]]
      .map(([n, s]) => `<div style="text-align:center"><div style="width:${n}px;height:${n}px">${s}</div><div style="font-size:11px;color:${col};margin-top:8px">${n}</div></div>`).join('')}
    <div style="text-align:center;margin-left:8px"><img src="icon16.png" width="96" height="96" style="image-rendering:pixelated;display:block"><div style="font-size:11px;color:${col};margin-top:4px">16 ×6 zoom</div></div></div>`;
  const body = `<div style="width:860px;height:560px;background:#fafafa;padding:26px;display:flex;flex-direction:column;gap:22px;font-family:'Segoe UI',sans-serif">
    <div style="font-size:16px;font-weight:700;color:#222">Flush — icon sizes (light toolbar / dark toolbar + 16px pixel zoom)</div>
    ${row('#ffffff', '#666')}${row('#35363a', '#cfcfd6')}</div>`;
  shot(htmlPage('tmp-contact', body), 'icons-contact.png', 860, 560, false);
}

console.log('DONE');
