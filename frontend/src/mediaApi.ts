import { ApiError, apiRequest, checkedAccount, type Account } from './authApi.ts';
import type { MediaAsset, MediaKind } from './domain.ts';

export type ServerMedia = { id: string; kind: MediaKind; name: string; mime: string; size: number; duration?: number | null; width?: number | null; height?: number | null; url: string };
export type GalleryKind = 'media' | 'files' | 'links' | 'voice' | 'gif';
export type GalleryItem = { attachment_id?: number; message_id: number; created_at: string; media?: ServerMedia; links?: string[] };
export type GalleryPage = { items: GalleryItem[]; next_before_id: number | null };
const mediaURL = /^\/api\/chats\/[1-9]\d*\/(?:messages\/[1-9]\d*\/media|media\/uploads|moments\/[1-9]\d*\/messages\/[1-9]\d*\/media)\/[a-f0-9]{32}$/;
export const validAvatarURL = (value: string) => /^\/api\/avatars\/[a-f0-9]{32}\.jpg$/.test(value);
export function isServerMedia(value: unknown): value is ServerMedia {
  const row = value as ServerMedia | null;
  return !!row && typeof row.id === 'string' && /^[a-f0-9]{32}$/.test(row.id)
    && ['photo', 'file', 'voice', 'circle', 'video'].includes(row.kind) && typeof row.name === 'string' && typeof row.mime === 'string'
    && Number.isSafeInteger(row.size) && row.size > 0 && (row.duration == null || Number.isFinite(row.duration) && row.duration > 0)
    && typeof row.url === 'string' && mediaURL.test(row.url) && row.url.endsWith(`/${row.id}`);
}
export function toMediaAsset(row: ServerMedia): MediaAsset {
  return { id: row.id, serverId: row.id, url: row.url, name: row.name, mime: row.mime, size: row.size, kind: row.kind,
    ...(row.duration == null ? {} : { duration: row.duration }),
    ...(row.width == null ? {} : { width: row.width }), ...(row.height == null ? {} : { height: row.height }) };
}
export function avatarAsset(url: string | null | undefined): MediaAsset | undefined {
  return url && validAvatarURL(url) ? { id: url, url, kind: 'photo', name: 'Аватар', size: 0, mime: 'image/jpeg' } : undefined;
}
export const mediaApi = {
  upload: async (userId: number, chatId: number, blob: Blob, kind: MediaKind, name: string, signal?: AbortSignal) => {
    // Rehydrate an IndexedDB Blob before handing its bytes to Safari's multipart encoder.
    const file = new File([await blob.arrayBuffer()], name, { type: blob.type || 'application/octet-stream' });
    signal?.throwIfAborted();
    const form = new FormData(); form.set('kind', kind); form.set('file', file);
    const value = await apiRequest<ServerMedia>(`/api/chats/${chatId}/media`, form, { signal, headers: { 'X-Media-User': String(userId) } });
    if (!isServerMedia(value) || value.kind !== kind || value.url !== `/api/chats/${chatId}/media/uploads/${value.id}`) throw new ApiError(502, 'Некорректный ответ о загрузке файла');
    return toMediaAsset(value);
  },
  discard: (userId: number, chatId: number, mediaId: string, signal?: AbortSignal) => apiRequest<void>(`/api/chats/${chatId}/media/uploads/${mediaId}`, undefined, { method: 'DELETE', signal, headers: { 'X-Media-User': String(userId) } }),
  avatar: async (userId: number, blob: Blob | null, signal?: AbortSignal) => {
    const form = new FormData(); if (blob) form.set('file', blob, 'avatar.jpg');
    const user = checkedAccount(await apiRequest<Account>('/api/user/me/avatar', blob ? form : undefined,
      { method: blob ? 'POST' : 'DELETE', signal, headers: { 'X-Media-User': String(userId) } }));
    if (user.id !== userId || (user.avatar_url != null && !validAvatarURL(user.avatar_url))) throw new ApiError(502, 'Некорректный ответ о сохранении аватара');
    return user;
  },
  gallery: async (chatId: number, kind: GalleryKind, beforeId?: number, signal?: AbortSignal) => {
    const params = new URLSearchParams({ kind }); if (beforeId) params.set('before_id', String(beforeId));
    const page = await apiRequest<GalleryPage>(`/api/chats/${chatId}/media?${params}`, undefined, { signal });
    if (!page || !Array.isArray(page.items) || !(page.next_before_id === null || Number.isSafeInteger(page.next_before_id) && page.next_before_id > 0)
      || page.items.some(item => !item || !Number.isSafeInteger(item.message_id) || item.message_id <= 0 || (kind === 'links'
        ? !Array.isArray(item.links) || item.links.some(url => typeof url !== 'string' || !/^https?:\/\//i.test(url))
        : !isServerMedia(item.media) || !item.media.url.startsWith(`/api/chats/${chatId}/messages/${item.message_id}/media/`)))) throw new ApiError(502, 'Не удалось прочитать материалы переписки');
    return page;
  },
};
