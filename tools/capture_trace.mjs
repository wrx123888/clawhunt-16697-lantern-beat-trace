#!/usr/bin/env node
// Convenience entry point kept for the bid's promised filename.
// The maintained implementation is tools/record_real_chrome.py (Playwright + CDP).
// This wrapper runs it with Python and forwards s1 / s2 / s3 arguments.
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.dirname(here);
const result = spawnSync('python', ['-X', 'utf8', path.join(here, 'record_real_chrome.py'), ...process.argv.slice(2)], {
  cwd: root,
  stdio: 'inherit',
});
process.exitCode = result.status === null ? 1 : result.status;
