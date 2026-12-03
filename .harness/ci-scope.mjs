#!/usr/bin/env node
// Selecciona patrones de tests; la ejecución pertenece al workflow de cada stack.
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const SENSITIVE = ['.github/', '.harness/', 'bin/', 'scripts/verify.sh', 'harness.config.json', 'harness.schema.json', 'harness.manifest.json', 'init.sh', 'init.ps1'];
const full = (reason) => ({ mode: 'full', reason, tests: [], families: [] });
const canonical = (value) => typeof value === 'string' && value.length > 0 && value.length < 1024
  && !value.startsWith('/') && !value.includes('\\') && !/[\x00-\x1f\x7f]/.test(value)
  && !value.split('/').some((part, i, parts) => part === '.' || part === '..' || (part === '' && i < parts.length - 1));
const strings = (values, check, nonempty = false) => Array.isArray(values) && (!nonempty || values.length > 0)
  && values.every(check);
const pattern = (value) => typeof value === 'string' && /^[A-Za-z0-9_./*?-]+$/.test(value) && canonical(value);
const keys = (value, allowed) => value && typeof value === 'object' && !Array.isArray(value)
  && Object.keys(value).every((key) => allowed.includes(key));

export function validConfig(config) {
  return keys(config, ['$schema', 'version', 'smoke', 'sensitive', 'families', 'affectedRunner']) && config.version === 1
    && (config.affectedRunner === undefined || (Array.isArray(config.affectedRunner) && config.affectedRunner.length > 0
      && config.affectedRunner.every(a => typeof a === 'string' && a.length > 0 && !/[\x00-\x1f\x7f]/.test(a))
      && !config.affectedRunner[0].startsWith('-')))
    && (config.$schema === undefined || typeof config.$schema === 'string')
    && strings(config.smoke, pattern, true) && strings(config.sensitive, canonical)
    && Array.isArray(config.families) && config.families.length > 0
    && config.families.every((family) => keys(family, ['name', 'paths', 'tests'])
      && typeof family.name === 'string' && /^[A-Za-z0-9_-]+$/.test(family.name)
      && strings(family.paths, canonical, true) && strings(family.tests, pattern, true))
    && new Set(config.families.map((family) => family.name)).size === config.families.length;
}
const matches = (file, prefix) => prefix.endsWith('/') ? file.startsWith(prefix) : file === prefix;

export function selectScope(config, paths, { event, configPath = '.harness/ci-map.json' } = {}) {
  if (event !== 'pull_request') return full('non-pr');
  if (!validConfig(config)) return full('invalid-config');
  if (!strings(paths, canonical, true) || paths.some((p) => p.endsWith('/'))) return full('invalid-diff');
  const sensitive = [...SENSITIVE, configPath, ...config.sensitive];
  if (paths.some((p) => sensitive.some((prefix) => matches(p, prefix)))) return full('sensitive');
  const affected = new Set();
  for (const file of paths) {
    const families = config.families.filter((family) => family.paths.some((prefix) => matches(file, prefix)));
    if (!families.length) return full('unknown-path');
    for (const family of families) affected.add(family.name);
  }
  const families = config.families.filter((family) => affected.has(family.name));
  return { mode: 'affected', reason: 'covered', tests: [...new Set([...config.smoke, ...families.flatMap((family) => family.tests)])], families: families.map((family) => family.name) };
}

export function run(args) {
  const options = {};
  for (let i = 0; i < args.length; i += 2) {
    if (!['--event', '--base', '--head', '--config'].includes(args[i]) || !args[i + 1] || options[args[i]] !== undefined) return full('invalid-options');
    options[args[i]] = args[i + 1];
  }
  if (options['--event'] !== 'pull_request') return full('non-pr');
  const configPath = options['--config'] || '.harness/ci-map.json';
  if (!canonical(configPath) || configPath.endsWith('/')) return full('invalid-config');
  let config;
  try {
    if (fs.realpathSync(configPath) !== path.resolve(configPath) || fs.statSync(configPath).size > 1048576) return full('invalid-config');
    config = JSON.parse(fs.readFileSync(configPath, 'utf8'));
  } catch { return full('invalid-config'); }
  if (!validConfig(config)) return full('invalid-config');
  const base = options['--base']; const head = options['--head'];
  if (![base, head].every((sha) => typeof sha === 'string' && /^[a-f0-9]{40,64}$/.test(sha))) return full('unavailable-diff');
  let paths;
  try {
    // Sin detección de renombrados, tanto la ruta anterior como la nueva se evalúan.
    const diff = execFileSync('git', ['diff', '--no-renames', '--name-only', '-z', `${base}...${head}`, '--'], { encoding: 'utf8', maxBuffer: 16 * 1024 * 1024, stdio: ['ignore', 'pipe', 'pipe'] });
    paths = diff.split('\0').filter(Boolean);
  } catch { return full('unavailable-diff'); }
  return selectScope(config, paths, { event: options['--event'], configPath });
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  console.log(JSON.stringify(run(process.argv.slice(2))));
}
