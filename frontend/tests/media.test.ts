import test from 'node:test';
import assert from 'node:assert/strict';
import { ApiError } from '../src/authApi.ts';
import { avatarAsset, isServerMedia, mediaApi, toMediaAsset } from '../src/mediaApi.ts';
import { isServerMessage, messengerApi, toChat, toMessage, toMoment } from '../src/messengerApi.ts';

const ident = 'a'.repeat(32);
const upload = { id: ident, kind: 'photo' as const, name: 'photo.jpg', mime: 'image/jpeg', size: 100, duration: null, url: `/api/chats/4/media/uploads/${ident}` };
const attachment = { ...upload, url: `/api/chats/4/messages/9/media/${ident}` };
const message = { id: 9, chat_id: 4, sender_id: 1, text: '', created_at: '2026-11-30T10:00:00Z', is_read: false, is_edited: false, reply_to_id: null, media: [attachment] };

test('upload uses real multipart, credentials and expected-account guard without overriding boundary', async () => {
  const previous = globalThis.fetch;
  globalThis.fetch = async (input, options) => {
    assert.equal(input, '/api/chats/4/media'); assert.equal(options?.credentials, 'include');
    assert.ok(options?.body instanceof FormData);
    const form = options.body;
    assert.equal(form.get('kind'), 'photo'); assert.equal((form.get('file') as File).name, 'original.png');
    assert.equal((options.headers as Record<string, string>)['Content-Type'], undefined);
    assert.equal((options.headers as Record<string, string>)['X-Media-User'], '1');
    return Response.json(upload);
  };
  try { const asset = await mediaApi.upload(1, 4, new Blob(['photo']), 'photo', 'original.png'); assert.equal(asset.serverId, ident); }
  finally { globalThis.fetch = previous; }
});
test('message media are validated against the exact message/chat, and map to remote sources', () => {
  assert.equal(isServerMessage(message), true);
  assert.equal(toMessage(message, 1).media?.[0].url, attachment.url);
  assert.equal(isServerMessage({ ...message, media: [{ ...attachment, url: `/api/chats/5/messages/9/media/${ident}` }] }), false);
  assert.equal(isServerMedia({ ...upload, url: 'https://other.example/photo.jpg' }), false);
  assert.equal(isServerMedia({ ...upload, url: 'javascript:alert(1)' }), false);
  assert.equal(isServerMedia({ ...upload, duration: Number.NaN }), false);
});
test('empty-caption media sends preserve stable idempotency key and reply', async () => {
  const previous = globalThis.fetch;
  const clientId = 'c5391a8d-b5af-4c87-8c40-cd033337efc0';
  globalThis.fetch = async (_input, options) => {
    assert.deepEqual(JSON.parse(options?.body as string), { text: '', attachment_ids: [ident], reply_to_id: 3, client_id: clientId });
    return Response.json({ ...message, reply_to_id: 3 });
  };
  try { await messengerApi.send(4, '', undefined, 3, [ident], clientId); }
  finally { globalThis.fetch = previous; }
});
test('avatars use authenticated server paths; chat and moment adapters preserve images', () => {
  const avatar_url = `/api/avatars/${ident}.jpg`;
  assert.equal(avatarAsset(avatar_url)?.url, avatar_url); assert.equal(avatarAsset('https://evil.example/photo'), undefined);
  const chat = toChat({ id: 4, created_at: message.created_at, unread_count: 0, partner: { id: 2, name: 'Test', username: '@test', avatar_url } });
  assert.equal(chat.avatar?.url, avatar_url);
  const snapshot = { ...attachment, url: `/api/chats/4/moments/3/messages/7/media/${ident}` };
  const moment = toMoment({ moment: { id: 3, chat_id: 4, author_id: 1, reason: 'Photo', response: null, created_at: message.created_at }, messages: [{ moments_id: 3, source_message_id: 9, author_name: 'Test', text: '', message_created_at: message.created_at, media: [snapshot] }] });
  assert.equal(moment.messages?.[0].media?.[0].url, snapshot.url);
});
test('gallery loads server pages and rejects media from another chat', async () => {
  const previous = globalThis.fetch;
  globalThis.fetch = async input => { assert.equal(input, '/api/chats/4/media?kind=media&before_id=50'); return Response.json({ items: [{ message_id: 9, attachment_id: 4, created_at: message.created_at, media: attachment }], next_before_id: 4 }); };
  try {
    assert.equal((await mediaApi.gallery(4, 'media', 50)).items.length, 1);
    globalThis.fetch = async () => Response.json({ items: [{ message_id: 9, media: { ...attachment, url: attachment.url.replace('/4/', '/5/') } }], next_before_id: null });
    await assert.rejects(mediaApi.gallery(4, 'media'), ApiError);
  } finally { globalThis.fetch = previous; }
});
test('failed uploads and discarded drafts are never reported as successful media', async () => {
  const previous = globalThis.fetch;
  globalThis.fetch = async () => Response.json({ detail: 'Too large' }, { status: 413 });
  try { await assert.rejects(mediaApi.upload(1, 4, new Blob(['file']), 'file', 'file.txt'), (error: unknown) => error instanceof ApiError && error.status === 413); }
  finally { globalThis.fetch = previous; }
  assert.equal(toMediaAsset(upload).serverId, ident);
});
