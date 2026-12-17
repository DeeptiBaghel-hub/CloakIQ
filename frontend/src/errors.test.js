import assert from 'node:assert/strict';
import { test } from 'node:test';
import { messageFrom, STARTING } from './errors.js';

test('uses the plain detail string our API sends', () => {
  assert.equal(messageFrom({ detail: 'Incorrect email or password.' }, 401), 'Incorrect email or password.');
});

test('names the field for a validation error instead of assuming it was the chat box', () => {
  const body = { detail: [{ loc: ['body', 'new_password'], msg: 'String should have at least 12 characters' }] };
  assert.equal(messageFrom(body, 422), 'New password: String should have at least 12 characters.');
  const question = { detail: [{ loc: ['body', 'question'], msg: 'String should have at least 3 characters' }] };
  assert.equal(messageFrom(question, 422), 'Question: String should have at least 3 characters.');
});

test('copes with odd validation payloads', () => {
  assert.equal(messageFrom({ detail: [{ msg: 'Field required' }] }, 422), 'Field required.');
  assert.equal(messageFrom({ detail: [] }, 422), 'Request failed (422)');
});

test('explains a sleeping free-tier server', () => {
  assert.equal(messageFrom({}, 503), STARTING);
  assert.equal(messageFrom(null, 500), 'Request failed (500)');
});
