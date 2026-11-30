import path from 'node:path';
import { fileURLToPath } from 'node:url';

export function pasa(modo, propio, evento, resultados) {
  if (!['affected', 'full'].includes(modo) || (evento !== 'pull_request' && modo !== 'full')) return false;
  const completo = modo === 'full';
  const activos = {
    alcance: true,
    'root-harness': !propio, 'root-harness-propio': propio,
    'engine-tests': !propio, 'engine-tests-propio': propio,
    python: completo, grabador: completo, mutacion: completo, puntuacion: completo,
    'diseno-renderizado': completo && !propio, 'diseno-renderizado-propio': completo && propio,
  };
  return Object.entries(activos).every(([job, activo]) =>
    resultados[job]?.result === (activo ? 'success' : 'skipped'));
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  if (!pasa(process.env.MODO, process.env.PROPIO === 'true', process.env.GITHUB_EVENT_NAME, JSON.parse(process.env.JOBS))) {
    console.error('Falta un control requerido para el alcance y el runner seleccionados.');
    process.exitCode = 1;
  }
}
