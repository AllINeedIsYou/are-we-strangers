import { Bell, ChevronRight } from 'lucide-react';
import type { PushNotifications } from './pushNotifications';
import { usePushSnapshot } from './useWebPush';

export default function PushSettings({ store }: { store: PushNotifications }) {
  const state = usePushSnapshot(store);
  return <details className="account-security-group">
    <summary><Bell /><span>Уведомления<small>{state.loading ? 'Проверяем…' : state.enabled ? 'Включены на этом устройстве' : 'Выключены на этом устройстве'}</small></span><ChevronRight /></summary>
    <div className="account-security-actions">
      {!state.supported ? <p className="security-notice">Этот браузер не поддерживает push-уведомления. На iPhone добавь сайт на экран «Домой» и открой его оттуда. Для телефона нужен адрес сайта с HTTPS.</p> : <>
        {!state.loading && !state.configured && !state.error && <p className="security-notice">Уведомления пока не настроены на сервере.</p>}
        {state.permission === 'denied' && <p className="security-notice">Уведомления запрещены в браузере. Разреши их в настройках этого сайта.</p>}
        <button className="security-action" disabled={state.busy || state.loading || (!state.enabled && (!state.configured || state.permission === 'denied'))} onClick={() => { void (state.enabled ? store.disable() : store.enable()); }}>
          <span>{state.busy ? 'Сохраняем…' : state.enabled ? 'Выключить уведомления' : 'Включить уведомления'}<small>Только на этом устройстве. Уведомления отдельных чатов настраиваются в профиле собеседника.</small></span><ChevronRight />
        </button>
      </>}
      {state.error && <p className="auth-error" role="alert">{state.error}</p>}
      {state.error && <button className="text-button" disabled={state.busy || state.loading} onClick={() => { void store.refresh(); }}>Повторить проверку</button>}
    </div>
  </details>;
}
