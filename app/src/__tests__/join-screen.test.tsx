import { router, useLocalSearchParams } from 'expo-router';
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

/** 여행방 화면(S7, A-08)이 아직 없으므로 받은 tripId만 보여 주는 화면으로 대신한다. */
function TripScreen() {
  const { tripId } = useLocalSearchParams<{ tripId: string }>();
  return <Text>여행방 {tripId}</Text>;
}

const routes = {
  index: () => <Text>여행방 목록</Text>,
  'join/[token]': JoinScreen,
  'trips/[tripId]/index': TripScreen,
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
  await renderRouter(routes);
  expect(listeners).not.toHaveLength(0);
  await act(async () => listeners.forEach((listener) => listener({ url })));
}

/** 초대 화면 경로를 바로 연다. */
async function openInvite(path = `/join/${TOKEN}`) {
  await renderRouter(routes, { initialUrl: path });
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

describe('참여 예외', () => {
  it.each([
    ['1자', '서'],
    ['13자', '가나다라마바사아자차카타파'],
    ['앞뒤 공백을 지우면 1자', '  서  '],
    ['빈 값', ''],
  ])('닉네임이 %s이면 요청하지 않고 입력란에 규칙을 안내한다(TC-10)', async (_case, nickname) => {
    const requests = fakeFetch(BASE_URL);
    await openInvite();

    await submitNickname(nickname);

    expect(screen.getByText('닉네임을 2~12자로 입력해 주세요.')).toBeOnTheScreen();
    expect(requests).toHaveLength(0);
  });

  it.each([
    ['2자', '서윤'],
    ['12자', '가나다라마바사아자차카타'],
    ['이모지 2개(코드 포인트 2개)', '😀😀'],
  ])('닉네임이 %s이면 참여를 요청한다(TC-10)', async (_case, nickname) => {
    const requests = fakeFetch(BASE_URL, { [JOIN]: [jsonResponse(201, trip)] });
    await openInvite();

    await submitNickname(nickname);

    expect(requestLines(requests)).toEqual([JOIN]);
    expect(screen.queryByText('닉네임을 2~12자로 입력해 주세요.')).toBeNull();
  });

  it('만료된 초대(410)면 "만료된 초대예요"를 보여 주고 입력란을 닫는다(TC-20)', async () => {
    fakeFetch(BASE_URL, {
      [JOIN]: [
        jsonResponse(410, {
          error: { code: 'INVITE_EXPIRED', message: '만료된 초대예요.', field: null },
        }),
      ],
    });
    await openInvite();

    await submitNickname('지우');

    expect(screen.getByRole('alert')).toHaveTextContent(/^만료된 초대예요/);
    expect(screen.queryByLabelText('닉네임')).toBeNull();
    await fireEvent.press(screen.getByRole('button', { name: '처음 화면으로' }));
    expect(screen).toHavePathname('/');
  });

  it('닉네임이 겹치면(409) 입력란에 안내하고 고쳐서 다시 참여할 수 있다', async () => {
    const requests = fakeFetch(BASE_URL, {
      [JOIN]: [
        jsonResponse(409, {
          error: { code: 'NICKNAME_TAKEN', message: '이미 쓰는 닉네임이에요.', field: 'nickname' },
        }),
        jsonResponse(201, trip),
      ],
    });
    await openInvite();

    await submitNickname('서윤');

    expect(
      screen.getByText('이미 쓰는 닉네임이에요. 다른 닉네임을 입력해 주세요.'),
    ).toBeOnTheScreen();
    expect(screen.getByLabelText('닉네임')).toHaveDisplayValue('서윤');

    await fireEvent.changeText(screen.getByLabelText('닉네임'), '서윤2');
    expect(screen.queryByText('이미 쓰는 닉네임이에요. 다른 닉네임을 입력해 주세요.')).toBeNull();
    await fireEvent.press(screen.getByRole('button', { name: '참여하기' }));
    expect(requestLines(requests)).toEqual([JOIN, JOIN]);
    expect(JSON.parse(String(requests[1].body))).toEqual({ nickname: '서윤2' });
  });

  it('서버가 닉네임 길이를 거절하면(422) 입력란에 규칙을 안내한다', async () => {
    fakeFetch(BASE_URL, {
      [JOIN]: [
        jsonResponse(422, {
          error: { code: 'INVALID_INPUT', message: '입력값을 확인해 주세요.', field: 'nickname' },
        }),
      ],
    });
    await openInvite();

    await submitNickname('지우');

    expect(screen.getByText('닉네임을 2~12자로 입력해 주세요.')).toBeOnTheScreen();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('입력란과 무관한 422는 화면 안내로 보여 준다', async () => {
    fakeFetch(BASE_URL, {
      [JOIN]: [
        jsonResponse(422, {
          error: { code: 'INVALID_INPUT', message: '입력값을 확인해 주세요.', field: null },
        }),
      ],
    });
    await openInvite();

    await submitNickname('지우');

    expect(screen.getByRole('alert')).toHaveTextContent('입력값을 확인해 주세요.');
    expect(screen.queryByText('닉네임을 2~12자로 입력해 주세요.')).toBeNull();
  });
});

describe('참여 후 이동', () => {
  it.each([
    ['새로 참여(201)', 201],
    ['이미 멤버(200)', 200],
  ])('%s하면 여행방 화면(/trips/{tripId})으로 이동한다', async (_case, status) => {
    fakeFetch(BASE_URL, { [JOIN]: [jsonResponse(status, trip)] });
    await openInvite();

    await submitNickname('지우');

    expect(screen).toHavePathname('/trips/trip-1');
    expect(screen.getByText('여행방 trip-1')).toBeOnTheScreen();
  });

  it('참여한 뒤 뒤로 가면 참여 화면이 아니라 이전 화면으로 간다', async () => {
    fakeFetch(BASE_URL, { [JOIN]: [jsonResponse(201, trip)] });
    await openInvite('/');
    await act(async () => router.push(`/join/${TOKEN}`));

    await submitNickname('지우');
    expect(screen).toHavePathname('/trips/trip-1');
    await act(async () => router.back());

    expect(screen).toHavePathname('/');
  });
});
