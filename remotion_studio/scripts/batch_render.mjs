/**
 * Persistent Remotion Batch Renderer (v96)
 * Reuses a SINGLE Chromium browser instance & bundle across dozens of overlays,
 * eliminating ~50+ cold-start Node/Chrome spawns per video.
 *
 * Usage: node scripts/batch_render.mjs <manifest.json>
 */
import fs from 'node:fs';
import path from 'node:path';
import { openBrowser, renderMedia, selectComposition } from '@remotion/renderer';

const manifestPath = process.argv[2];
if (!manifestPath || !fs.existsSync(manifestPath)) {
  console.error('Missing manifest JSON path');
  process.exit(1);
}

const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf-8'));
const serveUrl = String(manifest.serveUrl || '');
const browserExecutable = manifest.browserExecutable || undefined;
const concurrency = Math.max(1, Number(manifest.concurrency || 2));
const jobs = Array.isArray(manifest.jobs) ? manifest.jobs : [];

const results = [];
const nonGlJobs = jobs.filter((j) => !j.gl);
const glJobs = jobs.filter((j) => Boolean(j.gl));

async function runGroup(group, glMode) {
  if (!group.length) return;
  let browser = null;
  try {
    browser = await openBrowser('chrome', {
      browserExecutable,
      chromiumOptions: glMode ? { gl: glMode } : undefined,
    });
    for (const job of group) {
      const outPath = String(job.output || '');
      const partPath = `${outPath}.part.webm`;
      try {
        if (fs.existsSync(partPath)) fs.unlinkSync(partPath);
        const inputProps = job.props || {};
        const composition = await selectComposition({
          serveUrl,
          id: String(job.id),
          inputProps,
          puppeteerInstance: browser,
          timeoutInMilliseconds: 60000,
        });
        await renderMedia({
          composition,
          serveUrl,
          codec: 'vp9',
          pixelFormat: 'yuva420p',
          imageFormat: 'png',
          outputLocation: partPath,
          inputProps,
          puppeteerInstance: browser,
          concurrency,
          scale: job.scale ? Number(job.scale) : undefined,
          chromiumOptions: glMode ? { gl: glMode } : undefined,
          timeoutInMilliseconds: 180000,
        });
        if (fs.existsSync(partPath) && fs.statSync(partPath).size > 600) {
          fs.renameSync(partPath, outPath);
          results.push({ id: job.id, output: outPath, ok: true });
        } else {
          if (fs.existsSync(partPath)) fs.unlinkSync(partPath);
          results.push({ id: job.id, output: outPath, ok: false, error: 'empty_output' });
        }
      } catch (err) {
        try {
          if (fs.existsSync(partPath)) fs.unlinkSync(partPath);
        } catch {}
        results.push({
          id: job.id,
          output: outPath,
          ok: false,
          error: String(err?.message || err).slice(0, 240),
        });
      }
    }
  } finally {
    if (browser) {
      try {
        await browser.close({ silent: true });
      } catch {}
    }
  }
}

await runGroup(nonGlJobs, null);
if (glJobs.length) {
  const glByMode = new Map();
  for (const j of glJobs) {
    const key = String(j.gl);
    if (!glByMode.has(key)) glByMode.set(key, []);
    glByMode.get(key).push(j);
  }
  for (const [mode, list] of glByMode.entries()) {
    await runGroup(list, mode);
  }
}

const okCount = results.filter((r) => r.ok).length;
console.log(`BATCH_RESULT:${JSON.stringify({ total: jobs.length, ok: okCount, failed: jobs.length - okCount, results })}`);
