import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { access, mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';
import { compilerConfig } from '../src/compiler.mjs';

const exec = promisify(execFile);
const repoRoot = fileURLToPath(new URL('../', import.meta.url));

test('package manifest registers riffoid-ir-extract and its relative links exist', async () => {
  const pkg = JSON.parse(await readFile(join(repoRoot, 'package.json'), 'utf8'));
  assert.ok(pkg.pi.skills.includes('./skills/riffoid-ir-extract'));
  const skillPath = join(repoRoot, 'skills/riffoid-ir-extract/SKILL.md');
  const text = await readFile(skillPath, 'utf8');
  assert.doesNotMatch(text, /fused-only|acceptance\/fused-k2/);
  const linkTargets = [...text.matchAll(/\]\(([^)]+)\)/g)]
    .map((m) => m[1])
    .filter((target) => !/^(https?:|mailto:|#)/.test(target));
  assert.ok(linkTargets.length > 0);
  for (const target of linkTargets) {
    const clean = target.split('#')[0];
    await access(resolve(dirname(skillPath), clean));
  }
});

test('install-local makes riffoid-ir-extract discoverable in an empty HOME', async () => {
  const emptyHome = await mkdtemp(join(tmpdir(), 'riffoid-empty-home-'));
  try {
    const env = { ...process.env, HOME: emptyHome, USERPROFILE: emptyHome };
    await exec(process.execPath, [join(repoRoot, 'scripts/install-local.mjs')], { env });
    const installedSkill = join(emptyHome, '.pi/agent/skills/riffoid-ir-extract/SKILL.md');
    const content = await readFile(installedSkill, 'utf8');
    assert.match(content, /^---\r?\nname:\s*riffoid-ir-extract\b/);
    // Idempotent re-run
    await exec(process.execPath, [join(repoRoot, 'scripts/install-local.mjs')], { env });
  } finally {
    await rm(emptyHome, { recursive: true, force: true });
  }
});

test('riffoid-ir-extract Python test suite passes', async () => {
  const config = await compilerConfig();
  const candidates = [...new Set([process.env.RIFFOID_IR_EXTRACT_PYTHON, config.python, 'python3', 'python'].filter(Boolean))];
  let pythonBin;
  let fallbackBin;
  for (const candidate of candidates) {
    try {
      await exec(candidate, ['-c', 'import docx']);
      pythonBin = candidate;
      break;
    } catch {
      if (!fallbackBin) {
        try {
          await exec(candidate, ['--version']);
          fallbackBin = candidate;
        } catch {
          // try next candidate
        }
      }
    }
  }
  pythonBin ||= fallbackBin;
  assert.ok(pythonBin, `No Python executable found among: ${candidates.join(', ')}`);
  const { stdout, stderr } = await exec(
    pythonBin,
    ['-B', '-m', 'unittest', 'discover', '-s', 'skills/riffoid-ir-extract/tests', '-v'],
    { cwd: repoRoot, env: { ...process.env, PYTHONDONTWRITEBYTECODE: '1' }, maxBuffer: 8 * 1024 * 1024 },
  );
  assert.match(`${stdout}\n${stderr}`, /OK/);
});
