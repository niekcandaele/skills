#!/usr/bin/env node
// Render one HTML page the way a reader who never clicks would see it, and
// save what they would see: one PNG per desktop screen in scroll order, the
// first phone screens, a shrunken overview of the whole page, and the facts
// code can establish (script errors, sideways overflow, dark ground).
//
// Zero dependencies: Chrome is driven over its DevTools protocol with Node's
// built-in WebSocket.
//
//   node shoot.mjs <page.html> <out-dir>

import { spawn, spawnSync } from 'node:child_process';
import { mkdtempSync, mkdirSync, writeFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const DESKTOP = { width: 1440, height: 900 };
const PHONE = { width: 390, height: 844 };
const MAX_DESKTOP_SCREENS = 24;
const PHONE_SCREENS = 2;
const SETTLE_MS = 2500;
const CHROME = process.env.CHROME_BIN
  || ['google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser', 'chrome']
    .find((name) => spawnSync('which', [name]).status === 0);

const [pagePath, outDir] = process.argv.slice(2);
if (!pagePath || !outDir) {
  console.error('usage: node shoot.mjs <page.html> <out-dir>');
  process.exit(2);
}
if (!CHROME) {
  console.error('No Chrome or Chromium on PATH. Set CHROME_BIN to the browser binary.');
  process.exit(2);
}
mkdirSync(outDir, { recursive: true });

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function launchChrome(profileDir) {
  // Chrome's sandbox stays on. Where it cannot start (some containers), opt out with SHOOT_NO_SANDBOX=1.
  const sandbox = process.env.SHOOT_NO_SANDBOX === '1' ? ['--no-sandbox'] : [];
  const chrome = spawn(CHROME, [
    '--headless=new', ...sandbox, '--disable-gpu', '--hide-scrollbars',
    '--remote-debugging-port=0', `--user-data-dir=${profileDir}`, 'about:blank',
  ], { stdio: ['ignore', 'ignore', 'pipe'] });
  const endpoint = new Promise((resolveEndpoint, reject) => {
    let stderr = '';
    chrome.stderr.on('data', (chunk) => {
      stderr += chunk;
      const match = stderr.match(/DevTools listening on (ws:\/\/\S+)/);
      if (match) resolveEndpoint(match[1]);
    });
    chrome.on('exit', (code) => reject(new Error(`chrome exited (${code}): ${stderr}`)));
  });
  return { chrome, endpoint };
}

class Cdp {
  constructor(socket) {
    this.socket = socket;
    this.nextId = 1;
    this.pending = new Map();
    this.listeners = [];
    socket.addEventListener('message', (event) => {
      const message = JSON.parse(event.data);
      if (message.id) {
        const { resolve: done, reject } = this.pending.get(message.id);
        this.pending.delete(message.id);
        message.error ? reject(new Error(JSON.stringify(message.error))) : done(message.result);
      } else {
        for (const listener of this.listeners) listener(message);
      }
    });
  }
  send(method, params = {}, sessionId) {
    const id = this.nextId++;
    this.socket.send(JSON.stringify({ id, method, params, sessionId }));
    return new Promise((done, reject) => this.pending.set(id, { resolve: done, reject }));
  }
  waitFor(method, sessionId) {
    return new Promise((done) => {
      const listener = (message) => {
        if (message.method === method && message.sessionId === sessionId) {
          this.listeners.splice(this.listeners.indexOf(listener), 1);
          done(message.params);
        }
      };
      this.listeners.push(listener);
    });
  }
}

const PAGE_FACTS = `(() => {
  const doc = document.documentElement;
  const ground = [document.body, doc].map((el) => getComputedStyle(el).backgroundColor)
    .find((c) => !/rgba\\(0, 0, 0, 0\\)|transparent/.test(c)) || 'rgb(255, 255, 255)';
  const [r, g, b] = ground.match(/[\\d.]+/g).map(Number);
  return {
    height: Math.max(doc.scrollHeight, document.body.scrollHeight),
    overflowX: Math.max(doc.scrollWidth, document.body.scrollWidth) - window.innerWidth,
    ground,
    darkGround: (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255 < 0.35,
  };
})()`;

// Scroll to the bottom and back so anything revealed on scroll is revealed.
const SCROLL_THROUGH = `(async () => {
  const step = window.innerHeight * 0.8;
  for (let y = 0; y < document.documentElement.scrollHeight; y += step) {
    window.scrollTo(0, y);
    await new Promise((r) => setTimeout(r, 120));
  }
  window.scrollTo(0, 0);
  await new Promise((r) => setTimeout(r, 300));
})()`;

async function render(cdp, sessionId, url, viewport) {
  const call = (method, params) => cdp.send(method, params, sessionId);
  await call('Emulation.setDeviceMetricsOverride', {
    ...viewport, deviceScaleFactor: 1, mobile: viewport.width < 600,
  });
  await call('Emulation.setEmulatedMedia', {
    features: [{ name: 'prefers-reduced-motion', value: 'reduce' }],
  });
  const loaded = cdp.waitFor('Page.loadEventFired', sessionId);
  await call('Page.navigate', { url });
  await loaded;
  await sleep(SETTLE_MS);
  await call('Runtime.evaluate', { expression: SCROLL_THROUGH, awaitPromise: true });
  const { result } = await call('Runtime.evaluate', { expression: PAGE_FACTS, returnByValue: true });
  return result.value;
}

async function capture(cdp, sessionId, clip, file) {
  const { data } = await cdp.send('Page.captureScreenshot', {
    format: 'png', clip, captureBeyondViewport: true,
  }, sessionId);
  writeFileSync(file, Buffer.from(data, 'base64'));
}

const profileDir = mkdtempSync(join(tmpdir(), 'shoot-'));
const { chrome, endpoint } = launchChrome(profileDir);
try {
  const socket = new WebSocket(await endpoint);
  await new Promise((done) => socket.addEventListener('open', done));
  const cdp = new Cdp(socket);
  const { targetId } = await cdp.send('Target.createTarget', { url: 'about:blank' });
  const { sessionId } = await cdp.send('Target.attachToTarget', { targetId, flatten: true });

  const scriptErrors = [];
  cdp.listeners.push((message) => {
    if (message.sessionId !== sessionId) return;
    if (message.method === 'Runtime.exceptionThrown') {
      const details = message.params.exceptionDetails;
      scriptErrors.push(details.exception?.description?.split('\n')[0] || details.text);
    }
    if (message.method === 'Log.entryAdded' && message.params.entry.level === 'error') {
      scriptErrors.push(`${message.params.entry.text} ${message.params.entry.url || ''}`.trim());
    }
  });
  for (const domain of ['Page', 'Runtime', 'Log']) await cdp.send(`${domain}.enable`, {}, sessionId);

  const url = pathToFileURL(resolve(pagePath)).href;

  const desktop = await render(cdp, sessionId, url, DESKTOP);
  const screens = Math.min(Math.ceil(desktop.height / DESKTOP.height), MAX_DESKTOP_SCREENS);
  const files = [];
  for (let i = 0; i < screens; i++) {
    const file = `desktop-${String(i + 1).padStart(2, '0')}.png`;
    await capture(cdp, sessionId,
      { x: 0, y: i * DESKTOP.height, width: DESKTOP.width, height: DESKTOP.height, scale: 1 },
      join(outDir, file));
    files.push(file);
  }
  await capture(cdp, sessionId,
    { x: 0, y: 0, width: DESKTOP.width, height: Math.min(desktop.height, 16000), scale: 0.25 },
    join(outDir, 'overview.png'));

  const phone = await render(cdp, sessionId, url, PHONE);
  for (let i = 0; i < PHONE_SCREENS; i++) {
    await capture(cdp, sessionId,
      { x: 0, y: i * PHONE.height, width: PHONE.width, height: PHONE.height, scale: 1 },
      join(outDir, `phone-${String(i + 1).padStart(2, '0')}.png`));
  }

  const facts = {
    page: resolve(pagePath),
    desktopScreens: files,
    desktopScreensTotal: Math.ceil(desktop.height / DESKTOP.height),
    desktopHeight: desktop.height,
    desktopOverflowX: desktop.overflowX,
    phoneOverflowX: phone.overflowX,
    ground: desktop.ground,
    darkGround: desktop.darkGround,
    scriptErrors: [...new Set(scriptErrors)],
  };
  writeFileSync(join(outDir, 'shots.json'), JSON.stringify(facts, null, 2));
  console.log(JSON.stringify(facts));
  socket.close();
} finally {
  const exited = new Promise((done) => chrome.on('exit', done));
  chrome.kill();
  await exited;
  rmSync(profileDir, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
}
