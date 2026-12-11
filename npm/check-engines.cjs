'use strict';

const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');

readFileSync(join(__dirname, 'LICENSE'));

const { targets } = require('./vendor/engines.json');

const binaries = {
  'darwin-arm64': 'libpdfnora_pdfium.dylib',
  'darwin-x64': 'libpdfnora_pdfium.dylib',
  'linux-arm64': 'libpdfnora_pdfium.so',
  'linux-x64': 'libpdfnora_pdfium.so',
  'win32-x64': 'pdfnora_pdfium.dll',
};

assert.deepEqual(Object.keys(targets).sort(), Object.keys(binaries));

for (const [target, binary] of Object.entries(binaries)) {
  const folder = join(__dirname, 'vendor', target);
  assert.equal(targets[target].binary, binary);
  assert.ok(readFileSync(join(folder, 'licenses', 'pdfium.txt')).length);
  const hash = createHash('sha256').update(readFileSync(join(folder, binary))).digest('hex');
  assert.equal(hash, targets[target].sha256, `PDFium hash mismatch for ${target}`);
}
