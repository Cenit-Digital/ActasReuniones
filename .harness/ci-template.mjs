// Adaptador de la plantilla. Cada proyecto conserva los comandos de harness.config.json.
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { execFileSync, spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { run as resolver } from './ci-scope.mjs';

const full = (reason) => ({ mode: 'full', reason, tests: [], families: [] });
const validTests = (tests) => Array.isArray(tests) && tests.length > 0 && tests.every(t =>
  typeof t === 'string' && /^[A-Za-z0-9_./*?-]+$/.test(t) && !t.startsWith('-') &&
  !t.startsWith('/') && !t.split('/').some(p => ['', '.', '..'].includes(p)));
const validRunner = (runner) => Array.isArray(runner) && runner.length > 0 && runner.every(a =>
  typeof a === 'string' && a.length > 0 && !/[\x00-\x1f\x7f]/.test(a)) && !runner[0].startsWith('-');
function affectedRunner() {
  try {
    const runner = JSON.parse(fs.readFileSync('.harness/ci-map.json', 'utf8')).affectedRunner;
    return validRunner(runner) ? runner : null;
  } catch { return null; }
}

export function seleccionar(env) {
  if (env.GITHUB_EVENT_NAME !== 'pull_request') return full('non-pr');
  try {
    const { base, head } = JSON.parse(fs.readFileSync(env.GITHUB_EVENT_PATH)).pull_request;
    const plan = resolver([
      '--event',
      'pull_request',
      '--base',
      base.sha,
      '--head',
      head.sha,
      '--config',
      '.harness/ci-map.json',
    ]);
    return plan.mode === 'affected' && (!affectedRunner() || !validTests(plan.tests))
      ? full('ejecutor-no-disponible') : plan;
  } catch {
    return full('diff-no-disponible');
  }
}

export function ejecutarProyecto(plan) {
  const cmd = (...args) =>
    execFileSync(process.execPath, ['.harness/harness.mjs', ...args], { stdio: 'inherit' });
  const config = JSON.parse(fs.readFileSync('harness.config.json', 'utf8').replace(/^\uFEFF/, ''));
  if (!['affected', 'full'].includes(plan.mode)) throw Error('Alcance desconocido');
  if (plan.mode === 'affected' && !validTests(plan.tests))
    throw Error('Selección de pruebas inválida');
  const runner = affectedRunner();
  cmd('install');
  if (plan.mode === 'affected' && runner) {
    cmd('lint');
    execFileSync(runner[0], [...runner.slice(1), ...plan.tests], { stdio: 'inherit' });
    return;
  }
  cmd('init', '--environment-only');
  cmd('lint');
  if (!config.commands?.test?.trim() && config.rules?.require_tests_to_close)
    throw Error('El proyecto exige un comando de pruebas');
  if (config.commands?.test?.trim()) cmd('test');
  cmd('build');
  if (
    config.commands?.mutate?.trim() ||
    config.mutation?.targets?.length ||
    config.rules?.require_mutation_to_close
  )
    cmd('mutate');
}

// El job permanece en todos los PR para conservar el nombre de check requerido.
export function ejecutarMotor(plan, run = execFileSync) {
  if (!['affected', 'full'].includes(plan.mode)) throw Error('Alcance desconocido');
  if (plan.mode === 'full' || !validTests(plan.tests) || plan.tests.includes('.harness/test/engine.test.mjs'))
    run(process.execPath, ['--test', '.harness/test/engine.test.mjs'], { stdio: 'inherit' });
  else console.log('Motor: sin cambios afectados; check conservado.');
}

// Control de tres decisiones del selector. Solo cuentan fallos reales de aserción de la prueba prevista.
export function mutarSelector() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'mutacion-selector-'));
  const modulo = '.harness/ci-scope.mjs';
  const suite = '.harness/test/ci-scope.test.mjs';
  const fuente = fs.readFileSync(modulo, 'utf8');
  const mutantes = [
    ["if (event !== 'pull_request')", 'if (false)', 'push, nocturno y dispatch'],
    ['if (!families.length)', 'if (false)', 'desconocidos, diff vacío y rutas no canónicas'],
    ['...config.smoke, ...families.flatMap', '...families.flatMap', 'PR cubierto combina humo fijo'],
  ];
  try {
    fs.mkdirSync(path.join(dir, '.harness/test'), { recursive: true });
    fs.copyFileSync(suite, path.join(dir, suite));
    fs.writeFileSync(path.join(dir, modulo), fuente);
    execFileSync(process.execPath, ['--test', suite], { cwd: dir, stdio: 'pipe' });
    for (const [antes, despues, nombre] of mutantes) {
      if (fuente.split(antes).length !== 2) throw Error('Operador de mutación sin sitio único: ' + nombre);
      fs.writeFileSync(path.join(dir, modulo), fuente.replace(antes, despues));
      const prueba = spawnSync(
        process.execPath,
        ['--test', '--test-reporter=tap', '--test-name-pattern=' + nombre, suite],
        { cwd: dir, encoding: 'utf8' },
      );
      if (
        prueba.status !== 1 ||
        !prueba.stdout.includes('not ok 1 - ' + nombre) ||
        !prueba.stdout.includes('ERR_ASSERTION')
      )
        throw Error('El mutante no fue detectado por su aserción: ' + nombre);
      console.log('Mutante detectado: ' + nombre);
    }
    return mutantes.length;
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const op = process.argv[2];
  if (op === 'plan') {
    const plan = seleccionar(process.env);
    console.log(JSON.stringify(plan));
    if (process.env.GITHUB_OUTPUT)
      fs.appendFileSync(
        process.env.GITHUB_OUTPUT,
        'mode=' + plan.mode + '\nplan=' + JSON.stringify(plan) + '\n',
      );
  } else if (op === 'proyecto') ejecutarProyecto(JSON.parse(process.env.CI_PLAN));
  else if (op === 'motor') ejecutarMotor(seleccionar(process.env));
  else if (op === 'mutar') mutarSelector();
  else throw Error('Operación desconocida');
}
