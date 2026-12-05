import * as SecureStore from 'expo-secure-store';

import { apiBaseUrl } from '@/api/config';
import type { Invite } from '@/api/types';

export type RecentInvite = Pick<Invite, 'url' | 'expires_at'>;

type InviteStorage = { invite: RecentInvite | null; storageError: boolean };

const unsaved = new Map<string, RecentInvite>();

function inviteKey(tripId: string): string {
  const trip = encodeURIComponent(`${apiBaseUrl()}/${tripId}`).replace(
    /[^A-Za-z0-9.-]/g,
    (character) => '_' + character.charCodeAt(0).toString(16),
  );
  return `vamos.trip_invite.${trip}`;
}

export async function saveRecentInvite(tripId: string, invite: RecentInvite): Promise<boolean> {
  const key = inviteKey(tripId);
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
