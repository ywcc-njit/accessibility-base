'use strict';
/* Shared helpers for audit.cjs, keyboard.cjs and print_pdf.cjs.
   Nothing here hard-codes a path: Playwright, axe-core and the browser come from
   options, environment variables or the local node_modules folder. */
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const { pathToFileURL, fileURLToPath } = require('url');

class UsageError extends Error {}

const TOOL_VERSION = '1.0.0';

function loadPlaywright() {
  const names = [process.env.PLAYWRIGHT_MODULE, 'playwright', 'playwright-core'].filter(Boolean);
  for (const name of names) {
    try {
      return require(name);
    } catch (error) {
      if (error.code !== 'MODULE_NOT_FOUND') throw error;
    }
  }
  throw new UsageError('Playwright is not installed. Run "npm install" in tools/html, ' +
    'or set PLAYWRIGHT_MODULE to an installed playwright folder.');
}

/* Launch Chromium. An explicit path or channel wins; otherwise try Playwright's own
   Chromium, then installed Chrome, then Edge. */
async function launchBrowser(options = {}) {
  const { chromium } = loadPlaywright();
  const executablePath = options.browserPath || process.env.BROWSER_PATH;
  const channel = options.browserChannel || process.env.BROWSER_CHANNEL;
  const attempts = executablePath ? [{ executablePath }]
    : channel ? [channel === 'bundled' ? {} : { channel }]
      : [{}, { channel: 'chrome' }, { channel: 'msedge' }];
  let lastError;
  for (const attempt of attempts) {
    try {
      const browser = await chromium.launch({ headless: true, ...attempt });
      return { browser, how: attempt.executablePath || attempt.channel || 'bundled chromium' };
    } catch (error) {
      lastError = error;
    }
  }
  throw new UsageError('Could not start a browser. Install one with "npx playwright install chromium", ' +
    'or pass --browser-channel msedge|chrome, or --browser-path. Last error: ' +
    String(lastError && lastError.message).split('\n')[0]);
}

function loadAxe(axeOption) {
  let file = axeOption || process.env.AXE_PATH;
  if (!file) {
    try {
      file = require.resolve('axe-core/axe.min.js');
    } catch {
      throw new UsageError('axe-core not found. Run "npm install" in tools/html, or pass --axe / set AXE_PATH to axe.min.js.');
    }
  }
  if (!fs.existsSync(file)) throw new UsageError(`axe-core file not found: ${file}`);
  const source = fs.readFileSync(file, 'utf8');
  const version = (source.match(/axe v(\d+\.\d+\.\d+)/) || [])[1] || 'unknown';
  return { file, source, version };
}

function sha256(data) {
  return crypto.createHash('sha256').update(data).digest('hex');
}

function fileSha(file) {
  return fs.existsSync(file) && fs.statSync(file).isFile() ? sha256(fs.readFileSync(file)) : null;
}

/* A target is a local file or an http(s)/file URL. */
function resolveTarget(target) {
  if (/^(https?|file):/i.test(target)) {
    const local = /^file:/i.test(target) ? fileURLToPath(target) : null;
    return { target, url: target, path: local, sha256: local ? fileSha(local) : null };
  }
  const file = path.resolve(target);
  if (!fs.existsSync(file) || !fs.statSync(file).isFile()) throw new UsageError(`No such file: ${target}`);
  return { target, url: pathToFileURL(file).href, path: file, sha256: fileSha(file) };
}

/* Record every local file a page loads (stylesheets, scripts, images), so a report
   goes stale when any of them changes, not only the HTML file. */
function trackResources(page, mainPath) {
  const seen = new Set();
  page.on('request', request => {
    const url = request.url();
    if (!url.startsWith('file:')) return;
    try {
      const file = fileURLToPath(url.split('#')[0].split('?')[0]);
      if (!mainPath || path.resolve(file) !== path.resolve(mainPath)) seen.add(path.resolve(file));
    } catch { /* not a file path */ }
  });
  return () => [...seen].sort().map(file => ({ path: file, sha256: fileSha(file) }));
}

/* Steps are written "click:#id; press:Escape; wait:200". */
function parseSteps(text) {
  if (!text) return [];
  return text.split(';').map(s => s.trim()).filter(Boolean).map(step => {
    const i = step.indexOf(':');
    const action = (i < 0 ? step : step.slice(0, i)).trim();
    const arg = i < 0 ? '' : step.slice(i + 1).trim();
    if (!['click', 'press', 'focus', 'check', 'uncheck', 'wait', 'waitfor', 'fill', 'select'].includes(action.toLowerCase())) {
      throw new UsageError(`Unknown step "${step}". Use click, press, focus, check, uncheck, fill, select, wait or waitfor.`);
    }
    return { action: action.toLowerCase(), arg };
  });
}

async function runSteps(page, steps) {
  for (const { action, arg } of steps) {
    if (action === 'click') await page.locator(arg).first().click();
    else if (action === 'press') await page.keyboard.press(arg);
    else if (action === 'focus') await page.locator(arg).first().focus();
    else if (action === 'check') await page.locator(arg).first().check();
    else if (action === 'uncheck') await page.locator(arg).first().uncheck();
    else if (action === 'wait') await page.waitForTimeout(Number(arg) || 100);
    else if (action === 'waitfor') await page.waitForSelector(arg);
    else if (action === 'fill' || action === 'select') {
      const [selector, value] = arg.split('=');
      if (action === 'fill') await page.locator(selector).first().fill(value || '');
      else await page.locator(selector).first().selectOption(value || '');
    }
  }
}

function parseViewports(text) {
  return text.split(',').map(v => v.trim()).filter(Boolean).map(v => {
    const m = v.match(/^(\d+)x(\d+)$/);
    if (!m) throw new UsageError(`Bad viewport "${v}"; use WIDTHxHEIGHT, e.g. 320x900`);
    return { width: Number(m[1]), height: Number(m[2]) };
  });
}

/* Wait for the page to be ready: an optional selector, web fonts and images. */
async function settle(page, waitFor, ms = 150) {
  if (waitFor) await page.waitForSelector(waitFor, { timeout: 15000 });
  await page.evaluate(async () => {
    if (document.fonts && document.fonts.ready) await document.fonts.ready;
    await Promise.all([...document.images].map(img => img.complete ? null : new Promise(r => {
      img.addEventListener('load', r, { once: true });
      img.addEventListener('error', r, { once: true });
    })));
  });
  await page.waitForTimeout(ms);
}

function writeReport(file, report) {
  fs.mkdirSync(path.dirname(path.resolve(file)), { recursive: true });
  fs.writeFileSync(file, JSON.stringify(report, null, 2) + '\n');
}

function usageExit(error, usage) {
  if (error instanceof UsageError || (error && error.code && String(error.code).startsWith('ERR_PARSE_ARGS'))) {
    console.error(`error: ${error.message}`);
    if (usage) console.error(usage);
    process.exit(2);
  }
  console.error(error && error.stack || error);
  process.exit(2);
}

module.exports = {
  UsageError, TOOL_VERSION, loadPlaywright, launchBrowser, loadAxe, sha256, fileSha,
  resolveTarget, trackResources, parseSteps, runSteps, parseViewports, settle, writeReport, usageExit,
};
