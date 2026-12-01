import { rm } from 'node:fs/promises';
import { resolve } from 'node:path';

const root = resolve(import.meta.dirname, '..');
const generated = [
  'public',
  '.wrangler',
  '__pycache__',
  'tools/__pycache__',
  'data/paradigma/greaca/tabele_backup',
  'data/paradigma/greaca/tabele_tmp',
  'data/paradigma/greaca/tabele_test'
];

for (const path of generated) {
  await rm(resolve(root, path), { recursive: true, force: true });
}

console.log('Generated caches and local backups removed.');
