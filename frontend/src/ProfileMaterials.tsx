import { useEffect, useRef, useState } from 'react';
import { Download, File, Image, Link, Mic, Pause, Play, Video } from 'lucide-react';
import { useMediaURL } from './MediaView';
import { formatDuration } from './recording';
import { fileExtension, fileSize, filterMaterials, groupMaterials, linkDetails, materialDate, type ProfileMaterial, type ProfileTab } from './profileMaterialData';
import type { MediaAsset } from './domain';

const dateFormat = new Intl.DateTimeFormat('ru', { day: 'numeric', month: 'short', year: 'numeric' });
const dateLabel = (value?: string) => { const date = materialDate(value); return date ? dateFormat.format(date) : 'Дата не указана'; };
function MediaTile({ asset, onOpen }: { asset: MediaAsset; onOpen: () => void }) {
  const { url, missing } = useMediaURL(asset.id, asset.url);
  return <button className="profile-media-tile" onClick={onOpen} aria-label={`Открыть: ${asset.name}`}>
    {url ? asset.kind === 'photo' ? <img src={url} alt="" loading="lazy" /> : <video src={`${url}#t=0.1`} muted playsInline preload="metadata" /> : <Image />}
    {asset.kind !== 'photo' && <span><Video size={12} />{asset.duration ? formatDuration(asset.duration) : 'Видео'}</span>}
    {asset.mime === 'image/gif' && <span>GIF</span>}
    {missing && <small>Файл недоступен</small>}
  </button>;
}
function DocumentRow({ item }: { item: ProfileMaterial }) {
  const asset = item.asset!;
  const { url, missing } = useMediaURL(asset.id, asset.url);
  const extension = fileExtension(asset.name);
  return <a className="profile-document-row" href={url ? `${url}${asset.url ? '?download=true' : ''}` : undefined} download={asset.name} aria-label={`Скачать: ${asset.name}`}>
    <span className={`profile-file-badge ${['zip', 'rar', '7z', 'gz'].includes(extension) ? 'is-archive' : ''}`} aria-hidden="true">{extension}</span>
    <span className="profile-material-copy"><strong>{asset.name}</strong><small><Download size={13} />{missing ? 'Файл недоступен' : fileSize(asset.size)}<span aria-hidden="true">·</span>{dateLabel(item.createdAt)}</small></span>
  </a>;
}
function VoiceRow({ item }: { item: ProfileMaterial }) {
  const asset = item.asset!;
  const { url } = useMediaURL(asset.id, asset.url);
  const audio = useRef<HTMLAudioElement>(null);
  const [playing, setPlaying] = useState(false), [error, setError] = useState(false);
  useEffect(() => {
    const pauseOther = (event: Event) => { if ((event as CustomEvent).detail !== audio.current) audio.current?.pause(); };
    const element = audio.current;
    window.addEventListener('aws-playback', pauseOther);
    return () => { window.removeEventListener('aws-playback', pauseOther); element?.pause(); };
  }, []);
  return <div className="profile-audio-row">
    <audio ref={audio} src={url || undefined} preload="none" onPlay={() => { setPlaying(true); window.dispatchEvent(new CustomEvent('aws-playback', { detail: audio.current })); }} onPause={() => setPlaying(false)} onEnded={() => setPlaying(false)} />
    <button className="profile-audio-play" disabled={!url} aria-label={`${playing ? 'Приостановить' : 'Воспроизвести'} голосовое от ${dateLabel(item.createdAt)}`} onClick={() => {
      if (playing) audio.current?.pause(); else { setError(false); void audio.current?.play().catch(() => setError(true)); }
    }}>{playing ? <Pause /> : <Play />}</button>
    <span className="profile-material-copy"><strong>{dateLabel(item.createdAt)}</strong><small>{item.author || 'Голосовое сообщение'}</small>{error && <small role="alert">Не удалось воспроизвести. Попробуй ещё раз.</small>}</span>
    {asset.duration != null && <span className="profile-audio-duration">{formatDuration(asset.duration)}</span>}
  </div>;
}
function LinkRow({ item }: { item: ProfileMaterial }) {
  const { host, excerpt } = linkDetails(item.url!, item.text);
  return <a className="profile-link-row" href={item.url} target="_blank" rel="noopener noreferrer">
    <span className="profile-link-badge" aria-hidden="true">{Array.from(host)[0]?.toLocaleUpperCase('ru') || <Link />}</span>
    <span className="profile-material-copy"><strong>{host}</strong>{excerpt && <span className="profile-link-excerpt">{excerpt}</span>}<span className="profile-link-address">{item.url}</span></span>
  </a>;
}
const emptyText = { media: 'Здесь будут ваши фотографии и видео', files: 'Здесь будут файлы из переписки', links: 'Здесь будут ссылки из переписки', voice: 'Здесь будут голосовые сообщения', gif: 'Здесь будут GIF из переписки' };
export default function ProfileMaterials({ tab, items, onOpen }: { tab: ProfileTab; items: ProfileMaterial[]; onOpen: (asset: MediaAsset) => void }) {
  const displayed = filterMaterials(items, tab);
  if (!displayed.length) {
    const Icon = tab === 'voice' ? Mic : tab === 'files' ? File : tab === 'links' ? Link : Image;
    return <div className="profile-empty"><Icon /><p>{emptyText[tab]}</p></div>;
  }
  const groups = groupMaterials(displayed), grid = tab === 'media' || tab === 'gif';
  return <div className={`profile-materials ${grid ? 'profile-materials-grid' : 'profile-materials-list'}`}>
    <div className="profile-material-groups">{groups.map(group => <section key={group.key} className="profile-month-group" aria-label={group.label}>
      <h3 className="profile-month-label">{group.label}</h3>
      <div className={grid ? 'profile-media-grid' : 'profile-month-card'}>{group.items.map(item => grid
        ? <MediaTile key={item.id} asset={item.asset!} onOpen={() => onOpen(item.asset!)} />
        : tab === 'files' ? <DocumentRow key={item.id} item={item} />
        : tab === 'voice' ? <VoiceRow key={item.id} item={item} /> : <LinkRow key={item.id} item={item} />)}</div>
    </section>)}</div>
  </div>;
}
