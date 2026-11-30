import type { MediaAsset } from './domain.ts';

export type ProfileTab = 'media' | 'files' | 'links' | 'voice' | 'gif';
export type ProfileMaterial = { id: string; createdAt?: string; asset?: MediaAsset; url?: string; text?: string; author?: string };
export function filterMaterials(items: ProfileMaterial[], tab: ProfileTab) {
  return items.filter(item => tab === 'links' ? !!item.url : item.asset && (tab === 'media'
    ? ['photo', 'video', 'circle'].includes(item.asset.kind) && item.asset.mime !== 'image/gif'
    : tab === 'files' ? item.asset.kind === 'file' : tab === 'voice' ? item.asset.kind === 'voice' : item.asset.mime === 'image/gif'));
}
const monthFormat = new Intl.DateTimeFormat('ru', { month: 'long', year: 'numeric' });
export const materialDate = (value?: string) => value && Number.isFinite(Date.parse(value)) ? new Date(value) : null;
export function groupMaterials(items: ProfileMaterial[]) {
  const groups = new Map<string, { key: string; label: string; items: ProfileMaterial[] }>();
  const sorted = items.map((item, index) => ({ item, index })).sort((a, b) =>
    (materialDate(b.item.createdAt)?.getTime() ?? 0) - (materialDate(a.item.createdAt)?.getTime() ?? 0) || a.index - b.index);
  for (const { item } of sorted) {
    const date = materialDate(item.createdAt);
    const key = date ? `${date.getFullYear()}-${date.getMonth()}` : 'undated';
    if (!groups.has(key)) groups.set(key, { key, label: date ? monthFormat.format(date).replace(/\s*г\.$/, '') : 'Без даты', items: [] });
    groups.get(key)!.items.push(item);
  }
  return [...groups.values()];
}
export function fileSize(bytes: number) {
  const unit = bytes < 1024 ? 'Б' : bytes < 1024 ** 2 ? 'КБ' : 'МБ';
  const value = bytes / (unit === 'Б' ? 1 : unit === 'КБ' ? 1024 : 1024 ** 2);
  return `${new Intl.NumberFormat('ru', { maximumFractionDigits: unit === 'Б' ? 0 : 1 }).format(value)} ${unit}`;
}
export function fileExtension(name: string) {
  return name.match(/\.([a-z0-9]{1,8})$/i)?.[1].toLowerCase() || 'file';
}
export function linkDetails(url: string, text = '') {
  let host = url;
  try { host = new URL(url).hostname.replace(/^www\./, ''); } catch { /* Display the original address if parsing fails. */ }
  return { host, excerpt: text.replace(/https?:\/\/[^\s<>]+/gi, '').replace(/\s+/g, ' ').trim().slice(0, 240) };
}

export function materialCount(tab: ProfileTab, count: number) {
  const forms: Record<ProfileTab, [string, string, string]> = {
    media: ['медиафайл', 'медиафайла', 'медиафайлов'], gif: ['GIF', 'GIF', 'GIF'],
    files: ['файл', 'файла', 'файлов'], links: ['ссылка', 'ссылки', 'ссылок'],
    voice: ['аудиосообщение', 'аудиосообщения', 'аудиосообщений'],
  };
  const form = new Intl.PluralRules('ru').select(count);
  return forms[tab][form === 'one' ? 0 : form === 'few' ? 1 : 2];
}
