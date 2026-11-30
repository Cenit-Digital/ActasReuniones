import { appendFileSync, existsSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { run } from '../../.harness/ci-scope.mjs';

if (process.argv[2] === 'seleccionar') {
  let plan = run(['--event', process.env.GITHUB_EVENT_NAME, '--base', process.env.BASE || '', '--head', process.env.HEAD || '', '--config', 'scripts/ci/mapa.json']);
  if (plan.mode === 'affected' && !plan.tests.every(file => /^tests\/unit\/test_[a-z0-9_]+\.py$/.test(file) && existsSync(file))) {
    plan = {mode:'full',reason:'missing-test',tests:[]};
  }
  console.log(plan);
  appendFileSync(process.env.GITHUB_OUTPUT,`modo=${plan.mode}\npruebas=${JSON.stringify(plan.tests)}\n`);
} else if (process.argv[2] === 'probar') {
  const pruebas = JSON.parse(process.env.PRUEBAS);
  if (!Array.isArray(pruebas) || !pruebas.length || !pruebas.every(file =>
    typeof file === 'string' && /^tests\/unit\/test_[a-z0-9_]+\.py$/.test(file) && existsSync(file))) {
    throw new Error('Lista de pruebas afectadas inválida');
  }
  const resultado = spawnSync('uv',['run','--locked','pytest','--',...pruebas],{stdio:'inherit'});
  if (resultado.error) throw resultado.error;
  process.exitCode = resultado.status ?? 1;
} else {
  throw new Error('Acción de CI desconocida');
}
