import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
import test from 'node:test';
import { selectScope } from '../../.harness/ci-scope.mjs';

const mapa = JSON.parse(readFileSync(new URL('mapa.json', import.meta.url)));
const scope = (files, event='pull_request') => selectScope(mapa,files,{event});
test('las pruebas documentales y de unidad conservan el humo y la familia exacta',()=>{
  const docs = scope(['README.md']);
  assert.equal(docs.mode,'affected');
  assert.deepEqual(docs.tests,mapa.smoke);
  const unit = scope(['tests/unit/test_registro.py']);
  assert.equal(unit.mode,'affected');
  assert.ok(unit.tests.includes('tests/unit/test_registro.py'));
});
test('los cambios desconocidos, sensibles y las integraciones conservan todas las puertas',()=>{
  for(const ruta of ['docs/nuevo.py','tests/unit/nuevo.py','src/actas/mcp_token.py','migraciones/001.sql','cosmic-ray.toml','.github/workflows/harness-ci.yml']) {
    assert.equal(scope([ruta,'README.md']).mode,'full');
  }
  for(const evento of ['push','schedule','workflow_dispatch']) assert.equal(scope(['README.md'],evento).mode,'full');
  assert.equal(scope([]).mode,'full');
});

import { pasa } from './puerta.mjs';
test('cada job seleccionado debe haber pasado, también si cambia el runner', () => {
  const jobs=['alcance','root-harness','root-harness-propio','engine-tests','engine-tests-propio','python','grabador','mutacion','puntuacion','diseno-renderizado','diseno-renderizado-propio'];
  for (const pleno of [true,false]) for(const propio of [true,false]) {
    const sufijo=propio?'-propio':'';
    const activos=['alcance','root-harness'+sufijo,'engine-tests'+sufijo];
    if(pleno) activos.push('python','grabador','mutacion','puntuacion','diseno-renderizado'+sufijo);
    const estados=Object.fromEntries(jobs.map(job=>[job,{result:activos.includes(job)?'success':'skipped'}]));
    const modo=pleno?'full':'affected';
    assert.ok(pasa(modo,propio,'pull_request',estados));
    assert.equal(pasa(modo,propio,'schedule',estados),pleno);
    for(const job of activos) for(const result of ['failure','cancelled','skipped'])
      assert.equal(pasa(modo,propio,'pull_request',{...estados,[job]:{result}}),false);
  }
});

test('el CLI usa el diff Git y cae en completa si elimina la prueba seleccionada', async t => {
  const { cpSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } = await import('node:fs');
  const { execFileSync } = await import('node:child_process');
  const { join } = await import('node:path');
  const { tmpdir } = await import('node:os');
  const cwd = mkdtempSync(join(tmpdir(),'ci-actas-'));
  t.after(() => rmSync(cwd,{force:true,recursive:true}));
  const run = (cmd,args,env={}) => execFileSync(cmd,args,{cwd,env:{...process.env,...env},encoding:'utf8'}).trim();
  mkdirSync(join(cwd,'.harness'),{recursive:true});
  cpSync('.harness/ci-scope.mjs',join(cwd,'.harness/ci-scope.mjs'));
  cpSync('scripts/ci',join(cwd,'scripts/ci'),{recursive:true});
  mkdirSync(join(cwd,'tests/unit'),{recursive:true});
  for (const file of [...mapa.smoke,'tests/unit/test_registro.py','README.md']) writeFileSync(join(cwd,file),'baseline\n');
  const git=(...args)=>run('git',args);
  git('init','-q'); git('config','user.name','CI'); git('config','user.email','ci@example.invalid');
  git('add','.');git('commit','-qm','base');
  function select(change) {
    const base=git('rev-parse','HEAD'); change();git('add','-A');git('commit','-qm','cambio');
    const output=join(cwd,'.git','salida');
    writeFileSync(output,'');
    run(process.execPath,['scripts/ci/seleccion.mjs','seleccionar'],{GITHUB_EVENT_NAME:'pull_request',BASE:base,HEAD:git('rev-parse','HEAD'),GITHUB_OUTPUT:output});
    return readFileSync(output,'utf8');
  }
  assert.match(select(()=>writeFileSync(join(cwd,'README.md'),'actualizado\n')),/^modo=affected$/m);
  assert.match(select(()=>rmSync(join(cwd,'tests/unit/test_registro.py'))),/^modo=full$/m);
});

test('cada integración tiene un grupo propio y los commits de un mismo PR comparten grupo', () => {
  const workflow = readFileSync(new URL('../../.github/workflows/harness-ci.yml', import.meta.url), 'utf8');
  const concurrency = workflow.match(/^concurrency:\n((?:  [^\n]+\n)+)/m)?.[1];
  assert.ok(concurrency);
  assert.match(concurrency, /^  cancel-in-progress: \$\{\{ github.event_name == 'pull_request' \}\}$/m);
  const group = concurrency.match(/^  group: (.+)$/m)[1];
  function groupFor(event, run, pr) {
    const key = group
      .replace('${{ github.workflow }}', 'CI')
      .replace('${{ github.event.pull_request.number || github.sha }}', String(pr ?? 'mismo-commit'))
      .replace('${{ github.event_name }}', event)
      .replace('${{ github.event.pull_request.number || github.run_id }}', String(pr ?? run));
    assert.ok(!key.includes('${{'), 'Expresión de concurrencia desconocida: ' + group);
    return key;
  }
  for (const event of ['push', 'schedule']) {
    assert.equal(new Set([101, 102, 103].map(run => groupFor(event, run))).size, 3);
    assert.notEqual(groupFor(event, 101), groupFor('pull_request', 102, 101));
  }
  assert.equal(groupFor('pull_request', 101, 7), groupFor('pull_request', 102, 7));
  assert.notEqual(groupFor('pull_request', 101, 7), groupFor('pull_request', 102, 8));
});

test('las puertas externas de main notifican con permisos acotados en un runner público', () => {
  const leer = (nombre) => readFileSync(new URL('../../.github/workflows/' + nombre + '.yml', import.meta.url), 'utf8');
  const aviso = leer('incidencias-ci');
  const nombres = ['impeccable', 'imagen'].map(nombre => leer(nombre).match(/^name: (.+)$/m)[1]);
  assert.ok(aviso.includes('workflows: [' + nombres.map(nombre => "'" + nombre + "'").join(', ') + ']'));
  assert.match(aviso, /types: \[completed\]/);
  assert.match(aviso, /branches: \[main\]/);
  assert.match(aviso, /head_repository\.full_name == github\.repository/);
  assert.match(aviso, /workflow_run\.event == 'push' \|\| github\.event\.workflow_run\.event == 'schedule'/);
  assert.match(aviso, /runs-on: ubuntu-24\.04/);
  assert.doesNotMatch(aviso, /cenit-runners|pull_request_target|download-artifact|head_sha/);
  assert.deepEqual(aviso.match(/^\s*[\w-]+: write$/gm)?.map(linea => linea.trim()), ['issues: write']);
  assert.match(aviso, /permissions: \{\}/);
  assert.match(aviso, /persist-credentials: false/);
  assert.match(aviso, /workflow_run\.html_url/);
  assert.match(aviso, /--attempt "\$INTENTO"/);
  assert.match(aviso, /INTENTO: \$\{\{ github\.event\.workflow_run\.run_attempt \}\}/);
});

test('el job autoriza solo su checkout antes de seleccionar y escanear el historial', async t => {
  const { execFileSync } = await import('node:child_process');
  const { mkdtempSync, realpathSync, rmSync } = await import('node:fs');
  const { tmpdir } = await import('node:os');
  const { join } = await import('node:path');
  const workflow = readFileSync('.github/workflows/harness-ci.yml', 'utf8');
  const job = workflow.split('  alcance:\n')[1].split('\n  root-harness:')[0];
  const steps = job.split(/^      - /m);
  const trust = steps.findIndex(step => step.includes('safe.directory'));
  const checkout = steps.findIndex(step => step.startsWith('uses: actions/checkout@'));
  const plan = steps.findIndex(step => step.includes('scripts/ci/seleccion.mjs seleccionar'));
  const scan = steps.findIndex(step => step.includes('scripts/ci/secretos.sh'));
  assert.ok(checkout >= 0 && checkout < trust && trust < plan && plan < scan);

  const cwd = mkdtempSync(join(tmpdir(), 'actas-checkout-'));
  t.after(() => rmSync(cwd, {force: true, recursive: true}));
  const output = join(cwd, 'github-env');
  execFileSync('sh', ['-ec', steps[trust].split('run: |\n')[1]], {
    cwd, env: {...process.env, GITHUB_ENV: output, GIT_CONFIG_COUNT: '1'},
  });
  assert.deepEqual(readFileSync(output, 'utf8').trimEnd().split('\n'), [
    'GIT_CONFIG_COUNT=2', 'GIT_CONFIG_KEY_1=safe.directory', 'GIT_CONFIG_VALUE_1=' + realpathSync(cwd),
  ]);
});
