import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { existsSync } from 'node:fs';

const checker = fileURLToPath(new URL('./audio-clock-browser.py', import.meta.url));

test('fixture deck follows media clock without autonomous arrival motion', () => {
  const result = spawnSync('uv', ['run', '--frozen', 'python', checker], {
    encoding: 'utf8', timeout: 90000,
  });
  assert.equal(result.status, 0, `browser behavior failed:\n${result.stdout}\n${result.stderr}`);
});

test('indexAt selects the last cue at or before media time', () => {
  const require = createRequire(import.meta.url);
  assert.ok(existsSync(fileURLToPath(new URL('../audio_clock.js', import.meta.url))), 'media clock module must exist');
  const { indexAt } = require('../audio_clock.js');
  const cues = [{ t: 0.5 }, { t: 1.5 }, { t: 2.5 }];
  for (const [time, expected] of [[0, -1], [0.49, -1], [0.5, 0], [1.49, 0], [1.5, 1], [2.5, 2], [4, 2]]) {
    assert.equal(indexAt(cues, time), expected, `time ${time}`);
  }
  assert.equal(indexAt([], 4), -1);
  assert.equal(indexAt([{t: 1}, {t: 1}], 1), 1);
});
