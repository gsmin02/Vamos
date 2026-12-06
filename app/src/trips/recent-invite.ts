import * as SecureStore from 'expo-secure-store';
import { useCallback, useSyncExternalStore } from 'react';

import { apiBaseUrl } from '@/api/config';
import { reissueInvite } from '@/api/endpoints';
import { errorGuidance } from '@/api/error-guidance';
import type { Invite } from '@/api/types';

export type RecentInvite = Pick<Invite, 'url' | 'expires_at'>;

type InviteStorage = { invite: RecentInvite | null; storageError: boolean };
type ReissueSnapshot = {
  pending: boolean;
  replacement?: InviteStorage;
  feedback?: { message: string; isError: boolean };
};
type ReissueEntry = { snapshot: ReissueSnapshot; listeners: Set<() => void> };

const unsaved = new Map<string, RecentInvite>();
const idle: ReissueSnapshot = { pending: false };
const reissues = new Map<string, ReissueEntry>();

function inviteKey(tripId: string): string {
  const trip = encodeURIComponent(`${apiBaseUrl()}/${tripId}`).replace(
    /[^A-Za-z0-9.-]/g,
    (character) => '_' + character.charCodeAt(0).toString(16),
  );
  return `vamos.trip_invite.${trip}`;
}

export function saveRecentInvite(tripId: string, invite: RecentInvite): Promise<boolean> {
  return saveInvite(inviteKey(tripId), invite);
}

async function saveInvite(key: string, invite: RecentInvite): Promise<boolean> {
  const recent = { url: invite.url, expires_at: invite.expires_at };
  try {
    await SecureStore.setItemAsync(key, JSON.stringify(recent));
    unsaved.delete(key);
    return true;
  } catch {
    // 이미 발급된 링크는 이 실행 동안 사용하고, 무효가 된 이전 링크는 지운다.
    unsaved.set(key, recent);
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

export async function loadRecentInvite(tripId: string): Promise<InviteStorage> {
  const key = inviteKey(tripId);
  const inMemory = unsaved.get(key);
  if (inMemory) return { invite: inMemory, storageError: true };

  try {
    const stored = await SecureStore.getItemAsync(key);
    const invite: Partial<RecentInvite> | null = stored === null ? null : JSON.parse(stored);
    if (typeof invite?.url === 'string' && typeof invite.expires_at === 'string') {
      return { invite: { url: invite.url, expires_at: invite.expires_at }, storageError: false };
    }
    return { invite: null, storageError: false };
  } catch {
    return { invite: null, storageError: true };
  }
}
