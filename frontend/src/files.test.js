import assert from 'node:assert/strict';
import { test } from 'node:test';
import { fileKind, fileProblem, titleFromName } from './files.js';

test('knows which files are read in the browser and which need the server', () => {
  assert.equal(fileKind('notes.MD'), 'text');
  assert.equal(fileKind('a.txt'), 'text');
  assert.equal(fileKind('Handbook.PDF'), 'extract');
  assert.equal(fileKind('plan.docx'), 'extract');
  assert.equal(fileKind('old.doc'), null);
  assert.equal(fileKind('run.exe'), null);
  assert.equal(fileKind('noextension'), null);
});

test('rejects unsupported and oversized files with a reason', () => {
  assert.match(fileProblem({ name: 'a.exe', size: 10 }), /Choose a PDF/);
  assert.match(fileProblem({ name: 'a.txt', size: 1_000_001 }), /1 MB/);
  assert.match(fileProblem({ name: 'a.pdf', size: 10_000_001 }), /10 MB/);
  assert.equal(fileProblem({ name: 'a.pdf', size: 9_000_000 }), '');
});

test('makes a title the server will accept (no colons or odd spacing)', () => {
  assert.equal(titleFromName('Hostel_Rules: 2026-final.pdf'), 'Hostel Rules 2026 final');
  assert.equal(titleFromName(''), '');
});
