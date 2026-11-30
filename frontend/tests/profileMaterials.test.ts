import test from 'node:test';
import assert from 'node:assert/strict';
import { fileExtension, fileSize, groupMaterials, linkDetails, materialCount } from '../src/profileMaterialData.ts';

test('profile month groups order messages by date without changing the source or dropping repeats', () => {
  const items = [
    { id: 'old', createdAt: '2026-10-10T12:00:00+03:00' },
    { id: 'latest', createdAt: '2026-12-01T10:00:00+03:00' },
    { id: 'middle', createdAt: '2026-10-20T12:00:00+03:00' },
    { id: 'unknown' }, { id: 'invalid', createdAt: 'invalid' },
  ];
  const groups = groupMaterials(items);
  assert.deepEqual(groups.map(group => group.items.map(item => item.id)), [['latest'], ['middle', 'old'], ['unknown', 'invalid']]);
  assert.deepEqual(items.map(item => item.id), ['old', 'latest', 'middle', 'unknown', 'invalid']);
});
test('document labels retain small file sizes and handle long extensions', () => {
  assert.equal(fileExtension('Archive.ZIP'), 'zip'); assert.equal(fileExtension('README'), 'file');
  assert.equal(fileSize(324), '324 Б'); assert.equal(fileSize(1024), '1 КБ');
  assert.equal(fileSize(1572864), '1,5 МБ');
  assert.equal(materialCount('voice', 1), 'аудиосообщение'); assert.equal(materialCount('files', 2), 'файла');
});
test('link rows use the actual hostname and message excerpt without inventing webpage metadata', () => {
  assert.deepEqual(linkDetails('https://www.example.com/docs', 'Вот документ https://www.example.com/docs'), { host: 'example.com', excerpt: 'Вот документ' });
});
