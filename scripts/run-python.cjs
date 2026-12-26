const { spawnSync } = require('node:child_process');
const path = require('node:path');
const fs = require('node:fs');

const root = path.resolve(__dirname, '..');
const candidates = [
  path.join(root, '.venv', 'Scripts', 'python.exe'),
  path.join(root, '.venv', 'bin', 'python'),
];
const python = candidates.find((candidate) => fs.existsSync(candidate)) || 'python';
const args = process.argv.slice(2);
const result = spawnSync(python, args, { cwd: root, stdio: 'inherit', shell: false });

if (result.error) {
  console.error(result.error.message);
  process.exit(1);
}
process.exit(result.status ?? 1);
