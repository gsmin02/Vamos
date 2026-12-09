import * as Clipboard from 'expo-clipboard';
import { Stack } from 'expo-router';
import {
  act,
  fireEvent,
  renderRouter,
  screen,
  testRouter,
  waitFor,
} from 'expo-router/testing-library';
import { userEvent } from '@testing-library/react-native';
import * as SecureStore from 'expo-secure-store';
import { Share, Text } from 'react-native';

import { getTrip, reissueInvite } from '@/api/endpoints';
import { ApiError } from '@/api/errors';
import type { Invite, Trip } from '@/api/types';
import InviteScreen from '@/app/trips/[tripId]/invite';
import { items } from '@/test-utils/fake-secure-store';
import { colors, typography } from '@/theme/tokens';
import { saveRecentInvite } from '@/trips/recent-invite';

jest.mock('@/api/endpoints', () => ({ getTrip: jest.fn(), reissueInvite: jest.fn() }));
jest.mock('expo-clipboard', () => ({ setStringAsync: jest.fn() }));
jest.mock('expo-secure-store', () => jest.requireActual('@/test-utils/fake-secure-store'));
jest.mock('expo-file-system', () => jest.requireActual('@/test-utils/fake-file-system'));

const trip: Trip = {
  trip_id: 'b89bfa96-cf56-44bc-99fa-1364b859042a',
  name: '부산 여행',
  region_code: 'BUSAN',
  region_name: '부산',
  start_date: null,
  end_date: null,
  my_role: 'HOST',
  members: [
    {
      user_id: 'f44683b3-be1e-4201-9dd5-7eb60362f27c',
      nickname: '서윤',
      role: 'HOST',
      joined_at: '2026-12-01T10:00:00Z',
    },
  ],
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
// 화면에는 토큰 앞 4자만 보인다.
const SHOWN_INVITE = 'https://api.test/i/fake••••';
const SHOWN_REPLACEMENT = 'https://api.test/i/new-••••';
const invitePath = `/trips/${trip.trip_id}/invite`;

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
  it('화면에는 토큰 대부분을 가린 링크와 만료 예정 시각을 보여 주고 복사에는 전체 링크를 쓴다', async () => {
    jest.mocked(Clipboard.setStringAsync).mockResolvedValue(true);
    await saveRecentInvite(trip.trip_id, invite);
    await openInvite();

    expect(await screen.findByText(SHOWN_INVITE)).toBeOnTheScreen();
    expect(screen.queryByText(invite.url)).toBeNull();
    expect(screen.queryByText(/fake-token/)).toBeNull();
    // 2099-12-31T10:00:00Z는 UTC-10부터 UTC+13까지 같은 날짜다.
    expect(screen.getByText(/^2099-12-31 \d{2}:\d{2}까지 쓸 수 있어요\.$/)).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole('button', { name: '링크 복사' }));
    expect(Clipboard.setStringAsync).toHaveBeenCalledWith(invite.url, {
      android: { isSensitive: true },
    });
  });

  it('초대 링크 텍스트에서 시스템 복사 메뉴를 열 수 없다', async () => {
    await saveRecentInvite(trip.trip_id, invite);
    await openInvite();
    expect((await screen.findByText(SHOWN_INVITE)).props.selectable).not.toBe(true);
  });

  it('재발급 중 나갔다 다시 열면 복사·공유가 잠기고 완료되면 새 링크를 보낸다', async () => {
    const response = Promise.withResolvers<Invite>();
    const share = jest
      .spyOn(Share, 'share')
      .mockResolvedValue({ action: Share.sharedAction, activityType: undefined });
    jest.mocked(reissueInvite).mockReturnValueOnce(response.promise);
    jest.mocked(Clipboard.setStringAsync).mockResolvedValue(true);
    await saveRecentInvite(trip.trip_id, invite);
    await openInvite();
    await userEvent.press(await screen.findByRole('button', { name: '초대 링크 재발급' }));
    await screen.findByRole('button', { name: '발급하는 중' });
    await testRouter.replace('/');
    await testRouter.push(invitePath);
    await screen.findByText(SHOWN_INVITE);

    const copyButton = screen.getByRole('button', { name: '링크 복사' });
    const shareButton = screen.getByRole('button', { name: '공유하기' });
    expect(copyButton).toBeDisabled();
    expect(shareButton).toBeDisabled();
    expect(screen.getByRole('button', { name: '발급하는 중' })).toBeDisabled();
    await fireEvent.press(copyButton);
    await fireEvent.press(shareButton);
    expect(Clipboard.setStringAsync).not.toHaveBeenCalled();
    expect(share).not.toHaveBeenCalled();

    await act(() => response.resolve(replacement));
    expect(await screen.findByText(SHOWN_REPLACEMENT)).toBeOnTheScreen();
    expect(screen.queryByText(SHOWN_INVITE)).toBeNull();
    await fireEvent.press(screen.getByRole('button', { name: '링크 복사' }));
    await fireEvent.press(screen.getByRole('button', { name: '공유하기' }));
    expect(Clipboard.setStringAsync).toHaveBeenCalledWith(replacement.url, {
      android: { isSensitive: true },
    });
    expect(share).toHaveBeenCalledWith({ message: replacement.url });
    expect(reissueInvite).toHaveBeenCalledTimes(1);
  });

  it('여행방 상세 조회가 실패하면 안내하고 다시 조회한다', async () => {
    jest.mocked(getTrip).mockRejectedValueOnce(new ApiError('NETWORK_ERROR', 'offline', 0));
    await saveRecentInvite(trip.trip_id, invite);
    await openInvite();
    expect(await screen.findByRole('alert')).toHaveTextContent(/서버에 연결하지 못했어요/);
    await fireEvent.press(screen.getByRole('button', { name: '다시 시도' }));
    expect(await screen.findByText(SHOWN_INVITE)).toBeOnTheScreen();
    expect(screen.queryByRole('alert')).toBeNull();
    expect(getTrip).toHaveBeenCalledTimes(2);
  });

  it.each([
    ['NOT_FOUND', 404, '찾을 수 없어요.'],
    ['NOT_A_MEMBER', 403, '여행방 멤버만 볼 수 있어요. 방장에게 초대 링크를 요청해 주세요.'],
  ] as const)(
    '다시 조회해도 같은 %s는 다시 시도 대신 여행방 목록으로 나가게 한다',
    async (code, status, message) => {
      jest.mocked(getTrip).mockRejectedValueOnce(new ApiError(code, 'rejected', status));
      await openInvite();

      expect(await screen.findByRole('alert')).toHaveTextContent(message);
      expect(screen.queryByRole('button', { name: '다시 시도' })).toBeNull();
      await fireEvent.press(screen.getByRole('button', { name: '여행방 목록으로' }));
      expect(screen).toHavePathname('/');
      expect(getTrip).toHaveBeenCalledTimes(1);
    },
  );

  it('재발급 중 다시 연 화면에도 거절 안내를 표시하고 기존 링크를 다시 사용할 수 있다', async () => {
    const response = Promise.withResolvers<Invite>();
    jest.mocked(reissueInvite).mockReturnValueOnce(response.promise);
    await saveRecentInvite(trip.trip_id, invite);
    await openInvite();
    await userEvent.press(await screen.findByRole('button', { name: '초대 링크 재발급' }));
    await testRouter.replace('/');
    await testRouter.push(invitePath);
    expect(await screen.findByRole('button', { name: '링크 복사' })).toBeDisabled();

    await act(() => response.reject(new ApiError('RATE_LIMITED', 'limited', 429)));

    expect(await screen.findByRole('alert')).toHaveTextContent('잠시 후 다시 시도해 주세요.');
    expect(screen.getByText(SHOWN_INVITE)).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: '링크 복사' })).toBeEnabled();
  });

  it('클립보드 실패 응답과 예외를 안내한다', async () => {
    jest
      .mocked(Clipboard.setStringAsync)
      .mockResolvedValueOnce(false)
      .mockResolvedValueOnce(true)
      .mockRejectedValueOnce(new Error('clipboard unavailable'));
    await saveRecentInvite(trip.trip_id, invite);
    await openInvite();
    const copy = await screen.findByRole('button', { name: '링크 복사' });
    await fireEvent.press(copy);
    expect(await screen.findByRole('alert')).toHaveTextContent('초대 링크를 복사하지 못했어요.');
    await fireEvent.press(copy);
    expect(await screen.findByText('초대 링크를 복사했어요.')).toBeOnTheScreen();
    await fireEvent.press(copy);
    expect(await screen.findByRole('alert')).toHaveTextContent('초대 링크를 복사하지 못했어요.');
  });

  it('공유 시트를 열지 못하면 오류를 안내한다', async () => {
    jest.spyOn(Share, 'share').mockRejectedValueOnce(new Error('share unavailable'));
    await saveRecentInvite(trip.trip_id, invite);
    await openInvite();
    await fireEvent.press(await screen.findByRole('button', { name: '공유하기' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('공유 시트를 열지 못했어요.');
  });

  it('저장한 초대 링크를 붙여넣기 클립보드와 공유 시트로 보낸다', async () => {
    const share = jest
      .spyOn(Share, 'share')
      .mockResolvedValue({ action: Share.sharedAction, activityType: undefined });
    jest.mocked(Clipboard.setStringAsync).mockResolvedValue(true);
    await saveRecentInvite(trip.trip_id, invite);
    await openInvite();

    expect(await screen.findByText(SHOWN_INVITE)).toBeOnTheScreen();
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
    expect(await screen.findByText(SHOWN_REPLACEMENT)).toBeOnTheScreen();
    expect(screen.queryByText(SHOWN_INVITE)).toBeNull();
    await testRouter.replace('/');
    await testRouter.push(invitePath);
    expect(await screen.findByText(SHOWN_REPLACEMENT)).toBeOnTheScreen();
  });

  it.each([
    ['NOT_A_MEMBER', 403],
    ['NOT_FOUND', 404],
  ] as const)(
    '다시 등록한 기기처럼 %s를 받으면 저장해 둔 이전 신원의 링크를 지운다',
    async (code, status) => {
      await saveRecentInvite(trip.trip_id, invite);
      jest.mocked(getTrip).mockRejectedValueOnce(new ApiError(code, 'rejected', status));
      await openInvite();

      expect(await screen.findByRole('alert')).toBeOnTheScreen();
      await waitFor(() => expect(items.size).toBe(0));
    },
  );

  it.each(['not-a-uuid', 'trip-1', 'b89bfa96-cf56-44bc-99fa-1364b859042'])(
    '여행방 ID가 UUID가 아니면(%s) 조회하지 않고 찾을 수 없다고 안내한다',
    async (tripId) => {
      await renderRouter(
        { index: () => <Text>목록</Text>, 'trips/[tripId]/invite': InviteScreen },
        { initialUrl: `/trips/${tripId}/invite` },
      );

      expect(await screen.findByRole('alert')).toHaveTextContent('찾을 수 없어요.');
      expect(getTrip).not.toHaveBeenCalled();
      await fireEvent.press(screen.getByRole('button', { name: '여행방 목록으로' }));
      expect(screen).toHavePathname('/');
    },
  );

  it('목록에서 연 잘못된 여행방 ID 화면은 이전 화면으로 돌아갈 수 있다', async () => {
    await renderRouter({
      _layout: () => <Stack />,
      index: () => <Text>목록</Text>,
      'trips/[tripId]/invite': InviteScreen,
    });
    await testRouter.push('/trips/not-a-uuid/invite');

    await fireEvent.press(await screen.findByRole('button', { name: '이전 화면으로' }));

    expect(screen).toHavePathname('/');
    expect(screen.getByText('목록')).toBeOnTheScreen();
  });

  it('저장된 링크가 있어도 일반 멤버에게 표시하거나 재발급을 허용하지 않는다', async () => {
    await saveRecentInvite(trip.trip_id, invite);
    jest.mocked(getTrip).mockResolvedValue({ ...trip, my_role: 'MEMBER' });
    await openInvite();

    // 일행에게 보이는 유일한 안내이므로 안내 상자의 글자로 그린다.
    expect(await screen.findByText('방장에게 초대 링크를 요청해 주세요.')).toHaveStyle({
      ...typography.body,
      color: colors.text,
    });
    expect(screen.queryByText(SHOWN_INVITE)).toBeNull();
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
    expect(await screen.findByText(SHOWN_REPLACEMENT)).toBeOnTheScreen();
  });

  it('재발급 요청이 거절되면 오류를 표시하고 기존 링크를 유지한다', async () => {
    await saveRecentInvite(trip.trip_id, invite);
    jest.mocked(reissueInvite).mockRejectedValueOnce(new ApiError('RATE_LIMITED', 'limited', 429));
    await openInvite();
    await fireEvent.press(await screen.findByRole('button', { name: '초대 링크 재발급' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('잠시 후 다시 시도해 주세요.');
    expect(screen.getByText(SHOWN_INVITE)).toBeOnTheScreen();
  });

  it('보안 저장에 실패해도 방장이 방금 발급된 링크를 사용할 수 있다', async () => {
    await saveRecentInvite(trip.trip_id, invite);
    const save = jest
      .spyOn(SecureStore, 'setItemAsync')
      .mockRejectedValueOnce(new Error('storage unavailable'));
    await openInvite();
    await fireEvent.press(await screen.findByRole('button', { name: '초대 링크 재발급' }));

    expect(await screen.findByText(SHOWN_REPLACEMENT)).toBeOnTheScreen();
    expect(screen.getByRole('alert')).toHaveTextContent(/보안 저장소에 접근하지 못했어요/);
    // 다음 행동 안내(NFR-003): 앱을 닫으면 링크가 사라질 수 있고 다시 발급할 수 있다.
    expect(screen.getByRole('alert')).toHaveTextContent(/앱을 닫으면 이 링크가 사라질 수 있어요/);
    expect(screen.getByRole('alert')).toHaveTextContent(/초대 링크를 다시 발급/);
    expect(items.size).toBe(0);

    save.mockRestore();
    await saveRecentInvite(trip.trip_id, replacement);
  });

  it('보안 저장소를 읽지 못하면 링크가 없다고 하지 않고 불러오지 못했다고 안내한다', async () => {
    jest.spyOn(SecureStore, 'getItemAsync').mockRejectedValueOnce(new Error('storage unavailable'));
    await openInvite();

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(/저장된 초대 링크를 불러오지 못했어요/);
    expect(alert).toHaveTextContent(/초대 링크를 다시 발급해 주세요/);
    // 화면에 링크가 없으므로 "이 링크"를 가리키지 않는다.
    expect(alert).not.toHaveTextContent(/이 링크/);
    expect(screen.queryByText('기기에 저장된 초대 링크가 없어요.')).toBeNull();
    expect(screen.getByRole('button', { name: '초대 링크 재발급' })).toBeOnTheScreen();
  });
});
