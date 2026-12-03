import { requestSignal } from './requestSignal.ts';

export type Account = {
  id: number;
  phone: string;
  email: string;
  name: string;
  username: string;
  bio?: string | null;
  birthday?: string | null;
  avatar_url?: string | null;
  created_at: string;
  phone_verified_at: string | null;
  email_verified_at: string | null;
};

export type ProfileUpdate = { name?: string; username?: string; bio?: string | null; birthday?: string | null };

export type PhoneChallenge = {
  verification_token: string;
  verification_expires_at: string;
  telegram_url: string;
};
export type EmailChangeChallenge = PhoneChallenge;
export type Registration = { phone: string; email: string; name: string; username: string; password: string };
export type RegistrationResult = PhoneChallenge & { user: Account };

export class ApiError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

const fieldNames: Record<string, string> = {
  file: 'Файл', kind: 'Тип вложения', 'x-media-user': 'Аккаунт',
  phone: 'Номер телефона', email: 'Почта', new_email: 'Новая почта', verification_token: 'Заявка', name: 'Имя', username: 'Юзернейм',
  password: 'Пароль', new_password: 'Новый пароль', login: 'Логин', code: 'Код', token: 'Ссылка', bio: 'О себе', birthday: 'Дата рождения',
};

function errorMessage(payload: unknown, status: number): string {
  const detail = payload && typeof payload === 'object' && 'detail' in payload ? payload.detail : undefined;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    const messages = detail.map(item => {
      const field = Array.isArray(item?.loc) ? String(item.loc.at(-1)) : '';
      const label = fieldNames[field] || 'Поле';
      if (item?.type === 'missing') return `${label}: обязательное поле`;
      if (item?.type === 'string_too_short') return `${label}: слишком короткое значение`;
      if (item?.type === 'string_too_long') return `${label}: слишком длинное значение`;
      if (item?.type === 'string_pattern_mismatch') return `${label}: неверный формат`;
      if (field === 'email' || field === 'new_email') return 'Проверь адрес почты';
      if (field === 'phone') return 'Проверь номер телефона, включая код страны +7';
      if (typeof item?.msg === 'string' && /[а-яё]/i.test(item.msg)) return `${label}: ${item.msg.replace(/^Value error, /, '')}`;
      return `${label}: проверь введённое значение`;
    });
    return [...new Set(messages)].join('. ');
  }
  if (status === 401) return 'Необходимо войти в аккаунт';
  if (status === 429) return 'Слишком частые запросы. Подожди немного и попробуй ещё раз';
  if (status >= 500) return 'Сервер временно недоступен. Попробуй ещё раз позже';
  return 'Не удалось выполнить запрос. Попробуй ещё раз';
}

export async function apiRequest<T>(path: string, body?: unknown, options: { method?: string; signal?: AbortSignal; headers?: Record<string, string>; timeoutMs?: number } = {}): Promise<T> {
  const multipart = typeof FormData !== 'undefined' && body instanceof FormData;
  const cancellation = requestSignal([options.signal], options.timeoutMs ?? (multipart ? 180_000 : 30_000));
  try {
    const response = await fetch(path, {
      method: options.method || (body === undefined ? 'GET' : 'POST'),
      credentials: 'include',
      headers: { Accept: 'application/json', ...(body === undefined || multipart ? {} : { 'Content-Type': 'application/json' }), ...options.headers },
      ...(body === undefined ? {} : { body: multipart ? body as FormData : JSON.stringify(body) }),
      signal: cancellation.signal,
    });
    if (response.status === 204) return undefined as T;
    let payload: unknown;
    try { payload = await response.json(); } catch (error) {
      if (cancellation.signal.aborted) throw error;
      throw new ApiError(response.status, 'Сервер вернул неожиданный ответ. Попробуй ещё раз позже');
    }
    if (!response.ok) throw new ApiError(response.status, errorMessage(payload, response.status));
    return payload as T;
  } catch (error) {
    if (options.signal?.aborted) throw error;
    if (error instanceof ApiError) throw error;
    throw new ApiError(0, cancellation.signal.aborted || error instanceof Error && error.name === 'TimeoutError'
      ? 'Сервер долго не отвечает. Попробуй ещё раз'
      : 'Не удалось соединиться с сервером. Проверь подключение и попробуй ещё раз');
  } finally {
    cancellation.dispose();
  }
}

function request<T>(path: string, body?: unknown, options: { method?: string; signal?: AbortSignal; timeoutMs?: number } = {}): Promise<T> {
  return apiRequest<T>(`/api/auth${path}`, body, options);
}

export function checkedAccount(user: Account): Account {
  if (!user || typeof user.id !== 'number' || typeof user.name !== 'string' || typeof user.username !== 'string'
    || typeof user.email !== 'string' || typeof user.phone !== 'string'
    || (user.bio != null && typeof user.bio !== 'string') || (user.birthday != null && typeof user.birthday !== 'string')) {
    throw new ApiError(0, 'Не удалось прочитать данные аккаунта');
  }
  return user;
}

async function accountRequest(path: string, body?: unknown, signal?: AbortSignal, timeoutMs?: number): Promise<Account> {
  return checkedAccount(await request<Account>(path, body, { signal, timeoutMs }));
}

export const authApi = {
  me: (signal?: AbortSignal, timeoutMs?: number) => accountRequest('/me', undefined, signal, timeoutMs),
  login: (login: string, password: string) => accountRequest('/login', { login: login.trim(), password }),
  register: (data: Registration) => request<RegistrationResult>('/register', data),
  verifyPhone: (verification_token: string, code: string) => accountRequest('/verify-phone', { verification_token, code }),
  resendPhone: (phone: string, password: string) => request<PhoneChallenge>('/resend-phone-verification', { phone, password }),
  logout: () => request<void>('/logout', undefined, { method: 'POST' }),
  requestEmail: () => request<{ expires_at: string }>('/request-email-verification', undefined, { method: 'POST' }),
  verifyEmail: (token: string) => accountRequest('/verify-email', { token }),
  requestPasswordReset: async (email: string, signal?: AbortSignal) => {
    const result = await request<{ message: string }>('/request-password-reset', { email: email.trim() }, { signal });
    if (!result || typeof result.message !== 'string') throw new ApiError(0, 'Не удалось прочитать ответ сервера');
    return result;
  },
  resetPassword: (token: string, new_password: string, signal?: AbortSignal) => request<void>('/reset-password', { token, new_password }, { signal }),
  requestEmailChange: async (new_email: string, signal?: AbortSignal): Promise<EmailChangeChallenge> => {
    const challenge = await apiRequest<EmailChangeChallenge>('/api/user/me/email-change', { new_email: new_email.trim() }, { signal });
    if (!challenge || typeof challenge.verification_token !== 'string' || !challenge.verification_token
      || typeof challenge.verification_expires_at !== 'string' || !Number.isFinite(Date.parse(challenge.verification_expires_at))
      || typeof challenge.telegram_url !== 'string' || !telegramLink(challenge.telegram_url)) {
      throw new ApiError(0, 'Не удалось прочитать заявку. Попробуй создать новую ссылку');
    }
    return challenge;
  },
  confirmEmailChange: async (userId: number, verification_token: string, code: string, signal?: AbortSignal): Promise<Account> => {
    const user = checkedAccount(await apiRequest<Account>('/api/user/me/email-change/confirm', { verification_token, code }, { signal }));
    if (user.id !== userId) throw new ApiError(0, 'Сервер вернул данные другого аккаунта');
    return user;
  },
  updateProfile: async (userId: number, data: ProfileUpdate, signal?: AbortSignal): Promise<Account> => {
    const user = checkedAccount(await apiRequest<Account>('/api/user/me', data, { method: 'PATCH', signal }));
    if (user.id !== userId) throw new ApiError(0, 'Сервер вернул данные другого аккаунта');
    return user;
  },
};

export function telegramLink(value: string): string | null {
  try {
    const url = new URL(value);
    return url.protocol === 'https:' && url.hostname === 't.me' && !url.username && !url.password && !url.port ? url.href : null;
  } catch { return null; }
}

export function friendlyError(error: unknown): string {
  return error instanceof ApiError ? error.message : 'Что-то пошло не так. Попробуй ещё раз';
}
