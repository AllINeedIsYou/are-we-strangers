import { useEffect, useRef, useState } from 'react';
import { Archive, ArrowLeft, Bell, BellOff, BookOpen, Bookmark, ChevronRight, Clock3, Copy, Check, MessageCircle, Phone, Search, UserRound, Video, X } from 'lucide-react';
import Avatar from './Avatar';
import MediaView from './MediaView';
import ProfileMaterials from './ProfileMaterials';
import { filterMaterials, materialCount, type ProfileMaterial, type ProfileTab } from './profileMaterialData';
import type { Chat, DemoState, MediaAsset } from './domain';
import { profileBirthday } from './profile';
import useChatMedia from './useChatMedia';
import { toMediaAsset } from './mediaApi';

type StoryTab = 'moments' | 'questions' | 'chapters' | 'archive';
type NotificationSettings = { muted: boolean | undefined; busy: boolean; error: string; onChange: (muted: boolean) => Promise<boolean>; onRetry: () => void };
const tabs: [ProfileTab, string][] = [['media','Медиа'],['files','Файлы'],['links','Ссылки'],['voice','Аудиосообщения'],['gif','GIF']];

function MediaPreview({asset,onClose}:{asset:MediaAsset;onClose:()=>void}) {
  const dialog=useRef<HTMLDialogElement>(null);
  useEffect(()=>{const node=dialog.current!;node.showModal();return()=>node.close();},[]);
  return <dialog ref={dialog} className="profile-media-preview glass" aria-label={asset.name} onCancel={onClose} onClick={e=>{if(e.target===dialog.current)onClose();}}><header><span>{asset.name}</span><button aria-label="Закрыть медиа" onClick={onClose}><X/></button></header><MediaView asset={asset}/></dialog>;
}
export default function ContactProfile({open,chat,state,serverChapterCount,onClose,onStory,onCall,onSearch,notifications,onExpired,ownName}:{ownName?:string;open:boolean;chat:Chat;state:DemoState;serverChapterCount?:number;onClose:()=>void;onStory:(tab:StoryTab)=>void;onCall:()=>void;onSearch:()=>void;notifications?:NotificationSettings;onExpired?:()=>void}) {
  const [tab,setTab]=useState<ProfileTab>('media');
  const remote=useChatMedia(chat.serverId,tab,open,onExpired);
  const [details,setDetails]=useState<'about'|'story'>('about');
  const [compact,setCompact]=useState(false);
  const [preview,setPreview]=useState<MediaAsset|null>(null);
  const [demoMuted,setDemoMuted]=useState(()=>{if(chat.serverId)return false;try{return localStorage.getItem(`aws.muted.${chat.id}`)==='true';}catch{return false;}});
  const muted=notifications?notifications.muted??false:demoMuted;
  const back=useRef<HTMLButtonElement>(null);
  const scroller=useRef<HTMLDivElement>(null);
  useEffect(()=>{if(open){const frame=requestAnimationFrame(()=>back.current?.focus({preventScroll:true}));return()=>cancelAnimationFrame(frame);}},[open]);
  const messages=state.messages.filter(message=>message.chatId===chat.id&&!message.kind);
  const author = (message: typeof messages[number] | undefined) => message ? message.own ? ownName || 'Вы' : chat.name : undefined;
  const materials: ProfileMaterial[] = chat.serverId ? remote.items.flatMap<ProfileMaterial>(item => {
    const message = messages.find(message => message.serverId === item.message_id);
    const common = { createdAt: item.created_at, text: message?.text, author: author(message) };
    return item.media ? [{ ...common, id: `media-${item.attachment_id ?? item.message_id}-${item.media.id}`, asset: toMediaAsset(item.media) }]
      : [...new Set(item.links || [])].map((url, index) => ({ ...common, id: `link-${item.message_id}-${index}`, url }));
  }) : messages.flatMap<ProfileMaterial>(message => {
    const common = { createdAt: message.createdAt, text: message.text, author: author(message) };
    return tab === 'links' ? [...new Set(message.text.match(/https?:\/\/[^\s<>]+/gi) || [])].map((url, index) => ({ ...common, id: `${message.id}-${index}`, url: url.replace(/[.,!?;]+$/, '') }))
      : (message.media || []).map(asset => ({ ...common, id: `${message.id}-${asset.id}`, asset }));
  });
  const visibleMaterialCount = filterMaterials(materials, tab).length;
  const momentCount=state.moments.filter(moment=>moment.chatId===chat.id).length;
  const chapterCount=serverChapterCount ?? state.chapters.filter(chapter=>chapter.chatId===chat.id).length;
  const status=chat.serverId ? chat.username || 'Собеседник' : chat.online?'В сети':'был(а) недавно';
  function toggleMute(){
    if(notifications){void notifications.onChange(!muted);return;}
    setDemoMuted(value=>{const next=!value;try{localStorage.setItem(`aws.muted.${chat.id}`,String(next));}catch{/* Session preference still works. */}return next;});
  }
  return <section className={`contact-profile ${open?'profile-open':''} ${compact?'profile-compact':''}`} aria-label={`Профиль: ${chat.name}`} inert={!open}>
    <div ref={scroller} className="profile-scroll" onScroll={event=>setCompact(event.currentTarget.scrollTop>130)}>
      <header className="profile-topbar"><button ref={back} className="glass back-button" aria-label="Назад к переписке" onClick={onClose}><ArrowLeft/></button><div className="profile-compact-name" aria-hidden={!compact}><strong>{chat.name}</strong><small>{status}</small></div><button className="glass" aria-label="Поиск в этом чате" onClick={onSearch}><Search/></button></header>
      <div className="profile-content">
        <div className="profile-hero" aria-hidden={compact}><Avatar initial={chat.initial} asset={chat.avatar}/><h1>{chat.name}</h1><p className={chat.online?'online':''}>{status}</p></div>
        <nav className="profile-actions" aria-label="Действия с собеседником">
          <button onClick={onClose}><MessageCircle/><span>Чат</span></button><button onClick={onCall}><Phone/><span>Звонок</span></button><button onClick={onCall}><Video/><span>Видео</span></button><button onClick={toggleMute} disabled={!!notifications&&(notifications.busy||notifications.muted===undefined)} aria-busy={notifications?.busy||undefined} aria-pressed={notifications&&notifications.muted===undefined?undefined:muted}>{muted?<BellOff/>:<Bell/>}<span>{notifications?.busy?'Сохраняем…':notifications&&notifications.muted===undefined&&!notifications.error?'Загружаем…':muted?'Выключены':'Уведомления'}</span></button>
        </nav>
        {notifications?.error&&<div className="profile-notification-feedback"><p role="alert">{notifications.error}</p><button onClick={notifications.onRetry}>Повторить загрузку уведомлений</button></div>}
        <section className={`profile-details details-${details}`} aria-label="О собеседнике и ваша история">
          <div className="profile-details-tabs" role="tablist" aria-label="Раздел профиля"><span className="details-tab-indicator" aria-hidden="true"/>{([['about','О человеке'],['story','Ваша история']] as const).map(([key,label])=><button key={key} id={`details-tab-${key}`} role="tab" aria-selected={details===key} aria-controls={`details-panel-${key}`} tabIndex={details===key?0:-1} onClick={()=>setDetails(key)} onKeyDown={event=>{if(event.key==='ArrowRight'||event.key==='ArrowLeft'){event.preventDefault();const next=key==='about'?'story':'about';setDetails(next);document.getElementById(`details-tab-${next}`)?.focus();}}}>{key==='about'?<UserRound/>:<svg className="story-tab-star" viewBox="0 0 60 108" aria-hidden="true"><path fill="currentColor" d="M30 0C28 46 27 51 0 54C27 57 28 62 30 108C32 62 33 57 60 54C33 51 32 46 30 0Z"/></svg>}<span>{label}</span>{key==='story'&&momentCount+chapterCount>0&&<i aria-hidden="true"/>}</button>)}</div>
          <div className="profile-details-panels">
            <div id="details-panel-about" className={`profile-about details-pane ${details==='about'?'details-pane-active':''}`} role="tabpanel" aria-labelledby="details-tab-about" aria-hidden={details!=='about'} inert={details!=='about'}>
              <ProfileField label="Имя пользователя" value={chat.username?`@${chat.username.replace(/^@/,'')}`:undefined} empty="Не указано" copyable/>
              <ProfileField label="Номер телефона" value={chat.phone} empty="Не указан" copyable/>
              <ProfileField label="День рождения" value={profileBirthday(chat.birthday)} empty="Не указан"/>
              <ProfileField label="О себе" value={chat.bio} empty="Пока ничего не добавлено"/>
            </div>
            <div id="details-panel-story" className={`profile-story details-pane ${details==='story'?'details-pane-active':''}`} role="tabpanel" aria-labelledby="details-tab-story" aria-hidden={details!=='story'} inert={details!=='story'}>
              <p className="details-story-intro">То, что делает вас ближе</p>
              <button onClick={()=>onStory('moments')}><Bookmark/><span><strong>Ваши моменты</strong><small>{momentCount?`Сохранённые моменты · ${momentCount}`:'Сохранённые моменты'}</small></span><ChevronRight/></button>
              <button onClick={()=>onStory('questions')}><Clock3/><span><strong>Вопросы в будущее</strong><small>Один вопрос. Два ответа.</small></span><ChevronRight/></button>
              <button onClick={()=>onStory('chapters')}><BookOpen/><span><strong>Главы</strong><small>{chapterCount?`Ваши новые начала · ${chapterCount}`:'Новые начала вашей истории'}</small></span><ChevronRight/></button>
              {chat.serverId && <button onClick={()=>onStory('archive')}><Archive/><span><strong>Архив</strong><small>Моменты и вопросы, которые ты сохранил в архив</small></span><ChevronRight/></button>}
            </div>
          </div>
        </section>
        <section className="profile-material-section" aria-label="Вложения и ссылки">{visibleMaterialCount > 0 && <p className="profile-material-count">{visibleMaterialCount}{chat.serverId && remote.hasMore ? '+' : ''} {materialCount(tab, visibleMaterialCount)}</p>}<div className="profile-tabs" role="tablist" aria-label="Материалы переписки">{tabs.map(([key,label])=><button key={key} id={`profile-tab-${key}`} role="tab" aria-selected={key===tab} aria-controls="profile-tab-content" tabIndex={key===tab?0:-1} onClick={()=>setTab(key)} onKeyDown={event=>{const index=tabs.findIndex(([item])=>item===tab);if(event.key==='ArrowRight'||event.key==='ArrowLeft'){event.preventDefault();const next=tabs[(index+(event.key==='ArrowRight'?1:tabs.length-1))%tabs.length][0];setTab(next);document.getElementById(`profile-tab-${next}`)?.focus();}}}>{label}</button>)}</div>
        <div key={tab} id="profile-tab-content" className="profile-tab-content" role="tabpanel" aria-labelledby={`profile-tab-${tab}`}>
          {chat.serverId&&remote.loading&&!remote.items.length&&<p className="muted" role="status">Загружаем материалы…</p>}
          {chat.serverId&&remote.error&&<p className="history-error" role="alert">{remote.error} <button className="text-button" onClick={()=>void remote.retry()}>Повторить</button></p>}
          {(!chat.serverId || remote.items.length > 0 || !remote.loading && !remote.error) && <ProfileMaterials tab={tab} items={materials} onOpen={setPreview} />}
          {chat.serverId&&remote.hasMore&&<button className="secondary" disabled={remote.loading} onClick={()=>void remote.more()}>{remote.loading?'Загружаем…':'Показать ещё'}</button>}
        </div></section>
      </div>
    </div>
    {preview&&<MediaPreview asset={preview} onClose={()=>setPreview(null)}/>}
  </section>;
}
function ProfileField({label,value,empty,copyable=false}:{label:string;value?:string;empty:string;copyable?:boolean}){
  const [copied,setCopied]=useState(false);
  const [copyError,setCopyError]=useState(false);
  const reset=useRef<ReturnType<typeof setTimeout>|null>(null);
  useEffect(()=>()=>{if(reset.current)clearTimeout(reset.current);},[]);
  async function copy(){
    if(!value)return;
    try{await navigator.clipboard.writeText(value);setCopied(true);setCopyError(false);if(reset.current)clearTimeout(reset.current);reset.current=setTimeout(()=>setCopied(false),1800);}
    catch{setCopyError(true);}
  }
  return <div className="profile-field"><div><span className="profile-field-label">{label}</span><p className={value?'':'profile-field-empty'}>{value||empty}</p>{copyError&&<small role="alert">Не удалось скопировать. Можно выделить текст.</small>}</div>{copyable&&value&&<button aria-label={copied?`Скопировано: ${label}`:`Копировать: ${label}`} onClick={()=>void copy()}>{copied?<Check/>:<Copy/>}</button>}</div>;
}
