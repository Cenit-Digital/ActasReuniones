import test from 'node:test';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import assert from 'node:assert/strict';
import { report } from '../ci-report.mjs';

const options = { attempt: 1, event: 'push', branch: 'main', workflow: 'CI', status: 'failure', repo: 'org/repo', token: 'test', runUrl: 'https://github.com/org/repo/actions/runs/20' };
function fake({ issues = [], number = 2, attempt = 1, event = 'push', branch = 'main', headRepo = 'org/repo' } = {}) {
  const calls = [];
  const request = async (method, path, body) => {
    calls.push({ method, path, body });
    if (path.endsWith('/actions/runs/20')) return { workflow_id: 1, name: 'CI', run_number: number, run_attempt: attempt, event, head_branch: branch, repository: { full_name: 'org/repo' }, head_repository: { full_name: headRepo } };
    if (path.includes('/actions/workflows/')) return { workflow_runs: [] };
    if (method === 'GET' && path.includes('/issues?')) return path.endsWith('page=1') ? issues : [];
    if (method === 'GET' && path.endsWith('/labels/harness-ci')) return {};
    if (method === 'POST' && path.endsWith('/issues')) { const issue = { number: 8, state: 'open', ...body }; issues.push(issue); return issue; }
    if (method === 'PATCH') { Object.assign(issues.find((i) => path.endsWith('/' + i.number)), body); return {}; }
    throw new Error('Petición inesperada ' + path);
  };
  return { calls, request, issues };
}
test('solo push/main y nocturno/main pueden escribir incidencias', async () => {
  for (const extra of [{ event: 'pull_request' }, { event: 'workflow_run' }, { branch: 'otra' }, { status: 'cancelled' }]) {
    const f = fake(); assert.equal((await report({ ...options, ...extra }, f.request)).action, 'skipped'); assert.equal(f.calls.length, 0);
  }
});
test('un fallo crea una incidencia y el reintento conserva una sola sin duplicar escrituras', async () => {
  const f = fake();
  assert.equal((await report(options, f.request)).action, 'created');
  assert.equal((await report(options, f.request)).action, 'unchanged');
  assert.equal(f.issues.length, 1);
  assert.equal(f.calls.filter((c) => c.method === 'POST').length, 1);
});
test('el verde cierra, una ejecución antigua no reabre y un nuevo fallo reutiliza la misma issue', async () => {
  const f = fake(); await report(options, f.request);
  assert.equal((await report({ ...options, status: 'success' }, f.request)).action, 'closed');
  const older = fake({ issues: f.issues, number: 1 });
  assert.equal((await report(options, older.request)).action, 'stale');
  assert.equal(f.issues[0].state, 'closed');
  const newer = fake({ issues: f.issues, number: 3 });
  assert.equal((await report(options, newer.request)).action, 'updated');
  assert.equal(f.issues.length, 1); assert.equal(f.issues[0].state, 'open');
});
test('un reintento antiguo no pisa el resultado de otro intento del mismo run', async () => {
  const f = fake({ attempt: 2 }); await report({ ...options, attempt: 2 }, f.request);
  const old = fake({ issues: f.issues, attempt: 1 });
  assert.equal((await report({ ...options, status: 'success' }, old.request)).action, 'stale');
});
test('se comprueban los metadatos del run y la URL antes de escribir', async () => {
  for (const settings of [{ event: 'pull_request' }, { branch: 'otra' }, { headRepo: 'fork/repo' }]) {
    const f = fake(settings); await assert.rejects(report(options, f.request));
    assert.equal(f.calls.filter((c) => c.method !== 'GET').length, 0);
  }
  for (const attempt of [0, NaN, 2]) {
    const f = fake();
    await assert.rejects(report({ ...options, attempt }, f.request));
    assert.equal(f.calls.filter((call) => call.method !== 'GET').length, 0);
  }
  await assert.rejects(report({ ...options, runUrl: 'https://evil.test/org/repo/actions/runs/20' }, fake().request));
});
test('busca incidencias más allá de la primera página', async () => {
  const f = fake(); await report(options, f.request);
  const request = async (method, path, body) => {
    if (path.includes('/issues?') && path.endsWith('page=1')) return Array.from({ length: 100 }, (_, i) => ({ number: 100 + i, body: 'otra' }));
    if (path.includes('/issues?') && path.endsWith('page=2')) return f.issues;
    return f.request(method, path, body);
  };
  assert.equal((await report(options, request)).action, 'unchanged');
});

test('la etiqueta ausente se crea y una carrera 422 no duplica la incidencia', async () => {
  for (const race of [false, true]) {
    const f = fake(); const calls = [];
    const request = async (method, route, body) => {
      if (route.endsWith('/labels/harness-ci')) throw Object.assign(new Error('404'), { status: 404 });
      if (method === 'POST' && route.endsWith('/labels')) {
        calls.push(body);
        if (race) throw Object.assign(new Error('422'), { status: 422 });
        return {};
      }
      return f.request(method, route, body);
    };
    assert.equal((await report(options, request)).action, 'created');
    assert.equal(calls.length, 1); assert.equal(f.issues.length, 1);
  }
});

test('un fallo histórico no crea issue tras un run nuevo aunque nunca hubiera incidencia', async () => {
  const f = fake();
  const request = async (method, route, body) => route.includes('/actions/workflows/')
    ? { workflow_runs: [{ head_branch: 'main', event: 'push', head_repository: { full_name: 'org/repo' }, run_number: 3, run_attempt: 1, status: 'completed', conclusion: 'success' }] }
    : f.request(method, route, body);
  assert.equal((await report(options, request)).action, 'stale');
  assert.equal(f.issues.length, 0);
});

test('un fallo actual avisa aunque exista otra ejecución pendiente o cancelada', async () => {
  for (const later of [{ status: 'queued', conclusion: null }, { status: 'in_progress', conclusion: null }, { status: 'completed', conclusion: 'cancelled' }]) {
    const f = fake();
    const request = async (method, route, body) => route.includes('/actions/workflows/')
      ? { workflow_runs: [{ head_branch: 'main', event: 'push', head_repository: { full_name: 'org/repo' }, run_number: 3, run_attempt: 1, ...later }] }
      : f.request(method, route, body);
    assert.equal((await report(options, request)).action, 'created');
  }
});
test('los verdes sucesivos mantienen cerrada la incidencia sin escribir en ella', async () => {
  const f = fake(); await report(options, f.request); await report({ ...options, status: 'success' }, f.request);
  const newer = fake({ issues: f.issues, number: 3 });
  assert.equal((await report({ ...options, status: 'success' }, newer.request)).action, 'unchanged');
  assert.equal(newer.calls.filter((c) => c.method !== 'GET').length, 0);
});
test('un workflow puede dar su propio texto de fallo y de recuperación, y uno con saltos o comentarios HTML se rechaza', async () => {
  const f = fake();
  const textos = { textoFallo: 'El arnés no está al día con la plantilla.', textoOk: 'El arnés vuelve a estar al día.' };
  await report({ ...options, ...textos }, f.request);
  assert.match(f.issues[0].body, /El arnés no está al día con la plantilla\./);
  assert.doesNotMatch(f.issues[0].body, /batería completa/);
  const g = fake({ number: 3, issues: f.issues });
  await report({ ...options, ...textos, status: 'success' }, g.request);
  assert.match(f.issues[0].body, /El arnés vuelve a estar al día\./);
  for (const malo of ['dos\nlíneas', '<!-- marca -->', '', 'x'.repeat(301)]) {
    await assert.rejects(report({ ...options, textoFallo: malo }, fake().request), /Texto de la incidencia no válido/);
  }
});

test('un aviso retrasado usa el intento del evento aunque la API ya devuelva el reintento', async () => {
  const initial = fake();
  await report(options, initial.request);
  const current = fake({ issues: initial.issues, attempt: 2 });
  await report({ ...options, attempt: 2, status: 'success' }, current.request);
  for (const issues of [current.issues, []]) {
    const delayed = fake({ attempt: 2, issues });
    assert.equal((await report(options, delayed.request)).action, 'stale');
    assert.equal(delayed.calls.filter((call) => call.method !== 'GET').length, 0);
  }
  assert.equal(initial.issues[0].state, 'closed');
});

test('la CLI obtiene el intento del workflow que produjo el resultado', (t) => {
  const directory = mkdtempSync(join(tmpdir(), 'ci-reintento-'));
  t.after(() => rmSync(directory, { recursive: true, force: true }));
  const eventPath = join(directory, 'evento.json');
  writeFileSync(eventPath, JSON.stringify({ workflow_run: { run_attempt: 1, html_url: options.runUrl } }));
  // La única consulta permitida devuelve el segundo intento, ya vigente en la API.
  const preload = join(directory, 'actions.mjs');
  writeFileSync(preload, `globalThis.fetch = async (url, init) => {
    if (init.method !== 'GET' || !url.endsWith('/actions/runs/20')) throw Error('Consulta inesperada');
    const repo = { full_name: 'org/repo' };
    return Response.json({ name: 'CI', event: 'push', head_branch: 'main', repository: repo, head_repository: repo,
      workflow_id: 1, run_number: 20, run_attempt: 2 });
  };`);
  for (const [event, reporterAttempt] of [['workflow_run', '2'], ['push', '1']]) {
    const cli = spawnSync(process.execPath, ['--import', preload, '.harness/ci-report.mjs',
      '--event', 'push', '--branch', 'main', '--workflow', 'CI', '--status', 'failure', '--run-url', options.runUrl], {
      encoding: 'utf8', env: { ...process.env, GITHUB_EVENT_NAME: event, GITHUB_EVENT_PATH: eventPath,
        GITHUB_RUN_ATTEMPT: reporterAttempt, GITHUB_TOKEN: 'test', GITHUB_REPOSITORY: 'org/repo' },
    });
    assert.equal(cli.status, 0, cli.stderr);
    assert.deepEqual(JSON.parse(cli.stdout), { action: 'stale' });
  }
});
