import * as SecureStore from 'expo-secure-store';
import { useCallback, useSyncExternalStore } from 'react';

import { apiBaseUrl } from '@/api/config';
import { reissueInvite } from '@/api/endpoints';
import { errorGuidance } from '@/api/error-guidance';
import type { Invite } from '@/api/types';
import {
  identityPrefix,
  installationPrefix,
  setSecureItem,
  trackIdentityKey,
} from '@/auth/secure-store';

export type RecentInvite = Pick<Invite, 'url' | 'expires_at'>;

type InviteStorage = { invite: RecentInvite | null; storageError: boolean };
type ReissueSnapshot = {
  pending: boolean;
  replacement?: InviteStorage;
  feedback?: { message: string; isError: boolean };
};
type ReissueEntry = { snapshot: ReissueSnapshot; listeners: Set<() => void> };

// 저장하지 못한 링크와 그 링크를 받은 설치·기기 신원 표식.
const unsaved = new Map<string, { invite: RecentInvite; owner: string }>();
const idle: ReissueSnapshot = { pending: false };
const reissues = new Map<string, ReissueEntry>();

function inviteKey(tripId: string): string {
  const trip = encodeURIComponent(`${apiBaseUrl()}/${tripId}`).replace(
    /[^A-Za-z0-9.-]/g,
    (character) => '_' + character.charCodeAt(0).toString(16),
  );
  return `vamos.trip_invite.${trip}`;
}

/** 링크를 받은 설치와 기기 신원. 앱을 다시 설치하거나 기기를 다시 등록하면 달라진다(설계서 13.2, D30). */
function ownerPrefix(): string {
  return installationPrefix() + identityPrefix(apiBaseUrl());
}

export function saveRecentInvite(tripId: string, invite: RecentInvite): Promise<boolean> {
  return saveInvite(inviteKey(tripId), invite);
}

/** 여행방의 최근 초대 링크를 지운다. 이 기기가 더 이상 그 여행방의 방장이 아닐 때 쓴다. */
export async function forgetRecentInvite(tripId: string): Promise<void> {
  const key = inviteKey(tripId);
  unsaved.delete(key);
  await SecureStore.deleteItemAsync(key).catch(() => undefined);
}

function isExpired(invite: RecentInvite): boolean {
  return !(Date.parse(invite.expires_at) > Date.now());
}

async function saveInvite(key: string, invite: RecentInvite): Promise<boolean> {
  const recent = { url: invite.url, expires_at: invite.expires_at };
  const owner = ownerPrefix();
  try {
    // 현재 설치와 기기 신원에 묶어 앱을 다시 설치하거나 기기를 다시 등록하면 이전 링크를 쓰지 않는다.
    await setSecureItem(key, owner + JSON.stringify(recent));
    trackIdentityKey(apiBaseUrl(), key);
    unsaved.delete(key);
    return true;
  } catch {
    // 이미 발급된 링크는 이 실행 동안 사용하고, 무효가 된 이전 링크는 지운다.
    unsaved.set(key, { invite: recent, owner });
    await SecureStore.deleteItemAsync(key).catch(() => undefined);
    return false;
  }
}

function reissueEntry(key: string): ReissueEntry {
  const existing = reissues.get(key);
  if (existing) return existing;
  const entry: ReissueEntry = { snapshot: idle, listeners: new Set() };
  reissues.set(key, entry);
  return entry;
}

function releaseEntry(key: string, entry: ReissueEntry) {
  if (!entry.snapshot.pending && entry.listeners.size === 0) reissues.delete(key);
}

function publish(entry: ReissueEntry, snapshot: ReissueSnapshot) {
  entry.snapshot = snapshot;
  entry.listeners.forEach((listener) => listener());
}

export function useRecentInviteReissue(tripId: string) {
  const key = inviteKey(tripId);
  const subscribe = useCallback(
    (listener: () => void) => {
      const entry = reissueEntry(key);
      entry.listeners.add(listener);
      return () => {
        entry.listeners.delete(listener);
        releaseEntry(key, entry);
      };
    },
    [key],
  );
  const getSnapshot = useCallback(() => reissues.get(key)?.snapshot ?? idle, [key]);
  const snapshot = useSyncExternalStore(subscribe, getSnapshot, getSnapshot);

  async function reissue() {
    const entry = reissueEntry(key);
    if (entry.snapshot.pending) return;
    const { replacement } = entry.snapshot;
    publish(entry, { pending: true, replacement });
    const result: ReissueSnapshot = { pending: false, replacement };
    try {
      const { url, expires_at } = await reissueInvite(tripId);
      const invite = { url, expires_at };
      const saved = await saveInvite(key, invite);
      result.replacement = { invite, storageError: !saved };
      result.feedback = { message: '새 초대 링크를 발급했어요.', isError: false };
    } catch (error) {
      result.feedback = { message: errorGuidance(error), isError: true };
    } finally {
      publish(entry, result);
      releaseEntry(key, entry);
    }
  }

  return { snapshot, getSnapshot, reissue };
}

/**
 * 기기에 둔 최근 초대 링크. 만료된 링크는 만료 안내를 위해 한 번 돌려주고 저장소와 메모리에서 지운다.
 * 이전 설치나 이전 기기 신원으로 저장한 링크는 지우고 없는 것으로 본다.
 */
export async function loadRecentInvite(tripId: string): Promise<InviteStorage> {
  const key = inviteKey(tripId);
  const prefix = ownerPrefix();
  const inMemory = unsaved.get(key);
  if (inMemory?.owner === prefix) {
    if (!isExpired(inMemory.invite)) return { invite: inMemory.invite, storageError: true };
    unsaved.delete(key);
    return { invite: inMemory.invite, storageError: false };
  }
  unsaved.delete(key);

  try {
    const stored = await SecureStore.getItemAsync(key);
    if (stored === null) return { invite: null, storageError: false };
    if (!stored.startsWith(prefix)) {
      await SecureStore.deleteItemAsync(key);
      return { invite: null, storageError: false };
    }
    const invite: Partial<RecentInvite> | null = JSON.parse(stored.slice(prefix.length));
    if (typeof invite?.url !== 'string' || typeof invite.expires_at !== 'string') {
      return { invite: null, storageError: false };
    }
    const recent = { url: invite.url, expires_at: invite.expires_at };
    if (isExpired(recent)) await SecureStore.deleteItemAsync(key);
    return { invite: recent, storageError: false };
  } catch {
    return { invite: null, storageError: true };
  }
}
