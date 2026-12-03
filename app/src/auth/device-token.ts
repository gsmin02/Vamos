// 기기 토큰의 등록과 보관. 토큰은 기기 보안 저장소(iOS Keychain, Android Keystore)에 둔다(설계서 16.1).

import * as SecureStore from 'expo-secure-store';

import { sendRequest } from '@/api/client';
import type { DeviceRegistration } from '@/api/types';

const TOKEN_KEY = 'vamos.device_token';

// 이번 실행에서 쓰는 토큰. 여러 요청이 같은 Promise를 기다리므로 기기 등록은 한 번만 한다.
let currentToken: Promise<string> | null = null;

/** 기기 등록과 토큰 발급 — POST /v1/devices. 토큰 보관은 getDeviceToken이 맡는다. */
export function registerDevice(): Promise<DeviceRegistration> {
  return sendRequest<DeviceRegistration>('POST', '/v1/devices');
}

/** 기기 토큰. 저장한 토큰이 없으면(첫 실행) 기기를 등록하고 보안 저장소에 둔다. */
export function getDeviceToken(): Promise<string> {
  return currentToken ?? remember(loadOrRegister());
}

/** 기기 토큰을 붙여 요청한다. */
export async function withDeviceToken<T>(send: (token: string) => Promise<T>): Promise<T> {
  return send(await getDeviceToken());
}

function remember(token: Promise<string>): Promise<string> {
  currentToken = token;
  // 등록에 실패하면 다음 요청이 다시 시도하도록 비운다.
  token.catch(() => {
    if (currentToken === token) {
      currentToken = null;
    }
  });
  return token;
}

async function loadOrRegister(): Promise<string> {
  return (await SecureStore.getItemAsync(TOKEN_KEY)) ?? registerAndSave();
}

async function registerAndSave(): Promise<string> {
  const { device_token: token } = await registerDevice();
  await SecureStore.setItemAsync(TOKEN_KEY, token);
  return token;
}
