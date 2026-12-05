import * as Clipboard from 'expo-clipboard';
import { fireEvent, renderRouter, screen, testRouter } from 'expo-router/testing-library';
import * as SecureStore from 'expo-secure-store';
import { Share, Text } from 'react-native';

import { getTrip, reissueInvite } from '@/api/endpoints';
import { ApiError } from '@/api/errors';
import type { Invite, Trip } from '@/api/types';
import InviteScreen from '@/app/trips/[tripId]/invite';
import { items } from '@/test-utils/fake-secure-store';
import { saveRecentInvite } from '@/trips/recent-invite';

jest.mock('@/api/endpoints', () => ({ getTrip: jest.fn(), reissueInvite: jest.fn() }));
jest.mock('expo-clipboard', () => ({ setStringAsync: jest.fn() }));
jest.mock('expo-secure-store', () => jest.requireActual('@/test-utils/fake-secure-store'));

const trip: Trip = {
  trip_id: 'trip-1',
  name: '부산 여행',
  region_code: 'BUSAN',
  region_name: '부산',
  start_date: null,
  end_date: null,
  my_role: 'HOST',
  members: [],
  candidate_count: 0,
  confirmed_count: 0,
  unresolved_count: 0,
  created_at: '2026-12-01T10:00:00Z',
};

const invite: Invite = {
  token: 'fake-token',
  url: 'https://api.test/i/fake-token',
  expires_at: '2099-12-31T10:00:00Z',
};
const replacement: Invite = {
  token: 'new-token',
  url: 'https://api.test/i/new-token',
  expires_at: invite.expires_at,
};
const invitePath = '/trips/trip-1/invite';

async function openInvite() {
  await renderRouter(
    { index: () => <Text>목록</Text>, 'trips/[tripId]/invite': InviteScreen },
    { initialUrl: invitePath },
  );
}

beforeEach(() => {
  jest.resetAllMocks();
  items.clear();
  jest.mocked(getTrip).mockResolvedValue(trip);
  jest.mocked(reissueInvite).mockResolvedValue(replacement);
});

afterEach(() => jest.restoreAllMocks());

describe('초대 공유', () => {
  it('저장한 초대 링크를 붙여넣기 클립보드와 공유 시트로 보낸다', async () => {
    const share = jest
      .spyOn(Share, 'share')
      .mockResolvedValue({ action: Share.sharedAction, activityType: undefined });
    jest.mocked(Clipboard.setStringAsync).mockResolvedValue(true);
    await saveRecentInvite(trip.trip_id, invite);
    await openInvite();

    expect(await screen.findByText(invite.url)).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole('button', { name: '링크 복사' }));
    expect(Clipboard.setStringAsync).toHaveBeenCalledWith(invite.url, {
      android: { isSensitive: true },
    });
    expect(await screen.findByText('초대 링크를 복사했어요.')).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole('button', { name: '공유하기' }));
    expect(share).toHaveBeenCalledWith({ message: invite.url });
  });

  it('재발급한 링크로 교체하고 화면을 다시 열어도 표시한다', async () => {
    await saveRecentInvite(trip.trip_id, invite);
    await openInvite();
    await fireEvent.press(await screen.findByRole('button', { name: '초대 링크 재발급' }));

    expect(reissueInvite).toHaveBeenCalledTimes(1);
    expect(reissueInvite).toHaveBeenCalledWith(trip.trip_id);
    expect(await screen.findByText(replacement.url)).toBeOnTheScreen();
    expect(screen.queryByText(invite.url)).toBeNull();
    await testRouter.replace('/');
    await testRouter.push(invitePath);
    expect(await screen.findByText(replacement.url)).toBeOnTheScreen();
  });

  it('저장된 링크가 있어도 일반 멤버에게 표시하거나 재발급을 허용하지 않는다', async () => {
    await saveRecentInvite(trip.trip_id, invite);
    jest.mocked(getTrip).mockResolvedValue({ ...trip, my_role: 'MEMBER' });
    await openInvite();

    expect(await screen.findByText('방장에게 초대 링크를 요청해 주세요.')).toBeOnTheScreen();
    expect(screen.queryByText(invite.url)).toBeNull();
    expect(screen.queryByRole('button', { name: '초대 링크 재발급' })).toBeNull();
    expect(reissueInvite).not.toHaveBeenCalled();
  });

  it('만료된 링크의 복사와 공유를 숨기고 방장이 직접 재발급할 수 있게 한다', async () => {
    await saveRecentInvite(trip.trip_id, { ...invite, expires_at: '2025-01-01T00:00:00Z' });
    await openInvite();

    expect(await screen.findByText('초대 링크가 만료됐어요.')).toBeOnTheScreen();
    expect(screen.queryByRole('button', { name: '링크 복사' })).toBeNull();
    expect(screen.queryByRole('button', { name: '공유하기' })).toBeNull();
    expect(reissueInvite).not.toHaveBeenCalled();
    await fireEvent.press(screen.getByRole('button', { name: '초대 링크 재발급' }));
    expect(await screen.findByText(replacement.url)).toBeOnTheScreen();
  });

  it('재발급 요청이 거절되면 오류를 표시하고 기존 링크를 유지한다', async () => {
    await saveRecentInvite(trip.trip_id, invite);
    jest.mocked(reissueInvite).mockRejectedValueOnce(new ApiError('RATE_LIMITED', 'limited', 429));
    await openInvite();
    await fireEvent.press(await screen.findByRole('button', { name: '초대 링크 재발급' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('잠시 후 다시 시도해 주세요.');
    expect(screen.getByText(invite.url)).toBeOnTheScreen();
  });

  it('보안 저장에 실패해도 방장이 방금 발급된 링크를 사용할 수 있다', async () => {
    await saveRecentInvite(trip.trip_id, invite);
    const save = jest
      .spyOn(SecureStore, 'setItemAsync')
      .mockRejectedValueOnce(new Error('storage unavailable'));
    await openInvite();
    await fireEvent.press(await screen.findByRole('button', { name: '초대 링크 재발급' }));

    expect(await screen.findByText(replacement.url)).toBeOnTheScreen();
    expect(screen.getByRole('alert')).toHaveTextContent(/보안 저장소에 접근하지 못했어요/);
    expect(items.size).toBe(0);

    save.mockRestore();
    await saveRecentInvite(trip.trip_id, replacement);
  });
});
