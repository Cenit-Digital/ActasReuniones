import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

// Ejercita el binario de Gitleaks fijado en CI con un marcador sin valor real.
const scanner = fileURLToPath(new URL('./scan-secrets.sh', import.meta.url));
const binary = resolve(process.argv[2]);
const root = mkdtempSync(join(tmpdir(), 'actas-secretos-'));
let cwd = join(root, 'repo');
const marker = 'public-test-' + 'fixture-only';
const env = { ...process.env, GITLEAKS_CONFIG: join(root, 'config.toml'),
  LC_ALL: 'C', GIT_CONFIG_COUNT: '0', GIT_CONFIG_GLOBAL: '/dev/null', GIT_CONFIG_NOSYSTEM: '1',
  GIT_AUTHOR_NAME: 'CI', GIT_AUTHOR_EMAIL: 'ci@example.invalid',
  GIT_COMMITTER_NAME: 'CI', GIT_COMMITTER_EMAIL: 'ci@example.invalid' };
const git = (...args) => execFileSync('git', args, {cwd, env, encoding: 'utf8'}).trim();

function commit(text) {
  writeFileSync(join(cwd, 'README.md'), text);
  git('add', 'README.md');
  git('commit', '-qm', 'fixture');
  return git('rev-parse', 'HEAD');
}
function scan(mode, base, head, extra = {}) {
  return spawnSync('bash', [scanner, binary, mode],
    {cwd, env: {...env, BASE_SHA: base, HEAD_SHA: head, ...extra}, encoding: 'utf8'});
}
function check(mode, base, head, leak) {
  const result = scan(mode, base, head);
  assert.equal(result.status, leak ? 1 : 0, result.stderr);
  if (leak) assert.match(result.stderr, /leaks found/);
}

try {
  mkdirSync(cwd);
  writeFileSync(env.GITLEAKS_CONFIG, `[[rules]]\nid="synthetic"\ndescription="CI fixture"\nregex="${marker}"\n`);
  git('init', '-q');
  const base = commit('start');
  const clean = commit('clean');
  check('affected', base, clean, false);
  commit(marker);
  const head = commit('removed');
  check('affected', base, head, true);
  for (const invalid of ['', '--all', 'f'.repeat(40)]) check('affected', invalid, head, true);
  check('full', '', '', true);
  const safe = commit('new clean revision');
  check('affected', head, safe, false);
  writeFileSync(join(cwd, 'untracked.txt'), marker);
  check('affected', head, safe, true);
  rmSync(join(cwd, 'untracked.txt'));

  cwd = join(root, 'incompleto');
  mkdirSync(cwd);
  git('init', '-q');
  const first = commit('first version');
  const blob = git('rev-parse', 'HEAD:README.md');
  const last = commit('last version');
  check('affected', last, last, false);
  const failures = [];
  function requireFailure(label, result, message) {
    if (result.status === null || result.status === 0 || !message.test(result.stderr))
      failures.push(label + ' (status ' + result.status + '): ' + result.stderr);
  }
  for (const mode of ['affected', 'full']) {
    requireFailure(mode + ' ownership', scan(mode, first, last, {GIT_TEST_ASSUME_DIFFERENT_OWNER: '1'}), /dubious ownership/);
  }
  rmSync(join(cwd, '.git', 'objects', blob.slice(0, 2), blob.slice(2)));
  for (const mode of ['affected', 'full']) {
    requireFailure(mode + ' missing blob', scan(mode, first, last), /unable to read|bad object|not a valid object/i);
  }
  assert.deepEqual(failures, []);
} finally {
  rmSync(root, {recursive: true, force: true});
}
