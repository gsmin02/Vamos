import { act, fireEvent, renderRouter, screen } from 'expo-router/testing-library';
import { Text } from 'react-native';

import type { Trip } from '@/api/types';
import JoinScreen from '@/app/join/[token]';
import { fakeFetch, jsonResponse, requestLines } from '@/test-utils/fake-fetch';

// 기기 등록은 A-01 테스트가 확인한다. 여기서는 등록한 토큰이 있다고 보고 참여 요청만 가짜 서버로 보낸다.
jest.mock('@/auth/device-token', () => ({
  withDeviceToken: <T,>(send: (token: string, baseUrl: string) => Promise<T>) =>
    send('device-token', 'https://api.test'),
}));

const BASE_URL = 'https://api.test';
const TOKEN = 'invite-token';
const JOIN = `POST /v1/invites/${TOKEN}/join`;

const trip: Trip = {
  trip_id: 'trip-1',
  name: '부산 여행',
  region_code: 'BUSAN',
  region_name: '부산',
  start_date: null,
  end_date: null,
  my_role: 'MEMBER',
  members: [],
  candidate_count: 0,
  confirmed_count: 0,
  unresolved_count: 0,
  created_at: '2026-12-01T10:00:00Z',
};

type UrlListener = (event: { url: string }) => void;

/**
 * 앱이 열려 있을 때 OS가 딥링크를 넘기는 것처럼 expo-linking의 'url' 이벤트를 보낸다.
 * Expo Router 테스트 도구는 expo-linking을 모킹해 두므로 그 모킹의 구독 함수를 가로챈다.
 */
async function openDeepLink(url: string) {
  const listeners: UrlListener[] = [];
  const expoLinking = jest.requireMock<typeof import('expo-linking')>('expo-linking');
  jest.spyOn(expoLinking, 'addEventListener').mockImplementation((_type, listener) => {
    listeners.push(listener);
    return { remove: () => undefined };
  });
  await renderRouter({ index: () => <Text>여행방 목록</Text>, 'join/[token]': JoinScreen });
  expect(listeners).not.toHaveLength(0);
  await act(async () => listeners.forEach((listener) => listener({ url })));
}

/** 초대 화면 경로를 바로 연다. */
async function openInvite(path = `/join/${TOKEN}`) {
  await renderRouter(
    { index: () => <Text>여행방 목록</Text>, 'join/[token]': JoinScreen },
    { initialUrl: path },
  );
}

async function submitNickname(nickname: string) {
  await fireEvent.changeText(screen.getByLabelText('닉네임'), nickname);
  await fireEvent.press(screen.getByRole('button', { name: '참여하기' }));
}

afterEach(() => {
  jest.restoreAllMocks();
});

describe('초대 딥링크', () => {
  it('vamos://join/{token}이 닉네임 입력 화면을 연다', async () => {
    await openDeepLink(`vamos://join/${TOKEN}`);

    expect(screen).toHavePathname(`/join/${TOKEN}`);
    expect(screen.getByText('여행방에 참여해요')).toBeOnTheScreen();
    expect(screen.getByLabelText('닉네임')).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: '참여하기' })).toBeOnTheScreen();
  });

  it('초대 토큰과 앞뒤 공백을 지운 닉네임으로 참여를 요청한다', async () => {
    const requests = fakeFetch(BASE_URL, { [JOIN]: [jsonResponse(201, trip)] });
    await openInvite();

    await submitNickname(' 지우 ');

    expect(requestLines(requests)).toEqual([JOIN]);
    expect(requests[0].headers.authorization).toBe('Bearer device-token');
    expect(JSON.parse(String(requests[0].body))).toEqual({ nickname: '지우' });
  });

  it('토큰의 특수 문자는 인코딩해 참여 경로 밖으로 새지 않게 한다', async () => {
    const requests = fakeFetch(BASE_URL);
    await openInvite('/join/a%2Fb%3Fc');

    await submitNickname('지우');

    expect(requestLines(requests)).toEqual(['POST /v1/invites/a%2Fb%3Fc/join']);
  });

  it('서버에 연결하지 못하면 안내하고 다시 참여할 수 있게 한다', async () => {
    const requests = fakeFetch(BASE_URL, {
      [JOIN]: [new TypeError('Network request failed'), jsonResponse(201, trip)],
    });
    await openInvite();

    await submitNickname('지우');

    expect(screen.getByRole('alert')).toHaveTextContent(
      '서버에 연결하지 못했어요. 인터넷 연결을 확인해 주세요.',
    );
    await fireEvent.press(screen.getByRole('button', { name: '참여하기' }));
    expect(requestLines(requests)).toEqual([JOIN, JOIN]);
  });
});
