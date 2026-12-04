// 기기 토큰의 등록과 보관. 토큰은 기기 보안 저장소(iOS Keychain, Android Keystore)에 둔다(설계서 16.1).

import { uuid } from 'expo';
import { File, Paths } from 'expo-file-system';
import * as SecureStore from 'expo-secure-store';

import { sendRequest } from '@/api/client';
import { apiBaseUrl } from '@/api/config';
import { ApiError } from '@/api/errors';
import type { DeviceRegistration } from '@/api/types';

const LEGACY_TOKEN_KEY = 'vamos.device_token';

// 같은 서버를 쓰는 여러 요청이 같은 Promise를 기다리므로 기기 등록은 한 번만 한다.
const currentTokens = new Map<string, Promise<string>>();

/** 기기 토큰. 현재 서버에 저장한 토큰이 없으면 기기를 등록하고 보안 저장소에 둔다. */
export function getDeviceToken(): Promise<string> {
  return tokenFor(apiBaseUrl());
}

function tokenFor(baseUrl: string): Promise<string> {
  return currentTokens.get(baseUrl) ?? remember(baseUrl, loadOrRegister(baseUrl));
}

/**
 * HTTP 401과 UNAUTHORIZED가 함께 오면 토큰을 지우고 다시 등록해 같은 요청을 한 번 더 보낸다(api.md 2장, D30).
 * 계약상의 인증 거절은 요청이 처리되기 전에 발생한다.
 */
export async function withDeviceToken<T>(
  send: (token: string, baseUrl: string) => Promise<T>,
): Promise<T> {
  const baseUrl = apiBaseUrl();
  const issued = tokenFor(baseUrl);
  const token = await issued;
  try {
    return await send(token, baseUrl);
  } catch (error) {
    if (!(error instanceof ApiError && error.status === 401 && error.code === 'UNAUTHORIZED')) {
      throw error;
    }
    return send(await renewDeviceToken(baseUrl, issued), baseUrl);
  }
}

/**
 * 서버가 받지 않은 토큰을 지우고 다시 등록한다.
 * 같은 토큰으로 401을 받은 다른 요청이 먼저 다시 등록했으면 그 토큰을 함께 쓴다.
 */
function renewDeviceToken(baseUrl: string, rejected: Promise<string>): Promise<string> {
  return currentTokens.get(baseUrl) === rejected
    ? remember(baseUrl, deleteAndRegister(baseUrl))
    : tokenFor(baseUrl);
}

function remember(baseUrl: string, token: Promise<string>): Promise<string> {
  currentTokens.set(baseUrl, token);
  // 등록에 실패하면 다음 요청이 다시 시도하도록 비운다.
  token.catch(() => {
    if (currentTokens.get(baseUrl) === token) {
      currentTokens.delete(baseUrl);
    }
  });
  return token;
}

function tokenKey(baseUrl: string): string {
  // SecureStore 키에 쓸 수 있도록 주소의 특수 문자를 충돌 없이 바꾼다.
  const server = encodeURIComponent(baseUrl).replace(
    /[^A-Za-z0-9.-]/g,
    (character) => '_' + character.charCodeAt(0).toString(16),
  );
  return `${LEGACY_TOKEN_KEY}.${server}`;
}

function installationPrefix(): string {
  // iOS Keychain은 앱 삭제 후 남을 수 있지만 앱의 문서 파일은 함께 지워진다(설계서 13.2).
  const marker = new File(Paths.document, 'vamos.installation');
  const savedId = marker.exists ? marker.textSync() : '';
  if (savedId) {
    return `${savedId}:`;
  }
  const id = uuid.v4();
  if (!marker.exists) {
    marker.create();
  }
  marker.writeSync(id);
  return `${id}:`;
}

async function loadOrRegister(baseUrl: string): Promise<string> {
  const key = tokenKey(baseUrl);
  const prefix = installationPrefix();
  const saved = await SecureStore.getItemAsync(key);
  if (saved?.startsWith(prefix)) {
    return saved.slice(prefix.length);
  }
  if (saved !== null) {
    await SecureStore.deleteItemAsync(key);
  }
  await SecureStore.deleteItemAsync(LEGACY_TOKEN_KEY);
  return registerAndSave(baseUrl, key, prefix);
}

async function registerAndSave(baseUrl: string, key: string, prefix: string): Promise<string> {
  const { device_token: token } = await sendRequest<DeviceRegistration>('POST', '/v1/devices', {
    baseUrl,
    validateBody: ({ device_token }) =>
      typeof device_token === 'string' && device_token.trim().length > 0,
  });
  await SecureStore.setItemAsync(key, prefix + token);
  return token;
}

async function deleteAndRegister(baseUrl: string): Promise<string> {
  await SecureStore.deleteItemAsync(tokenKey(baseUrl));
  return loadOrRegister(baseUrl);
}
