import { cp, mkdir, rm } from 'node:fs/promises';
import { resolve } from 'node:path';

const root = resolve(import.meta.dirname, '..');
const output = resolve(root, 'public');
const copyTargets = ['index.html', 'robots.txt', 'sitemap.xml', '_headers', 'css', 'js', 'data', 'litere', 'texte'];
const excludedPaths = [
  resolve(root, 'data/paradigma/greaca/tabele_backup'),
  resolve(root, 'data/paradigma/greaca/tabele_tmp'),
  resolve(root, 'data/paradigma/greaca/tabele_test')
];

await rm(output, { recursive: true, force: true });
await mkdir(output, { recursive: true });

for (const target of copyTargets) {
  await cp(resolve(root, target), resolve(output, target), {
    recursive: true,
    filter: source => !excludedPaths.some(path => source === path || source.startsWith(`${path}/`))
      && !source.includes('/__pycache__/')
      && !source.endsWith('/texte/_istoric_descarcari.json')
      && !source.endsWith('/texte/README.md')
  });
}

console.log(`Static site generated in ${output}`);
