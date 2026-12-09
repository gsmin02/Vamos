import { router, Stack, useLocalSearchParams } from 'expo-router';
import { act, fireEvent, renderRouter, screen } from 'expo-router/testing-library';
import { Text } from 'react-native';

import type { Trip } from '@/api/types';
import JoinScreen from '@/app/join/[token]';
import { fakeFetch, jsonResponse, requestLines } from '@/test-utils/fake-fetch';
import { colors, typography } from '@/theme/tokens';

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
 * OS가 앱에 넘기는 딥링크를 흉내 낸다. initialUrl은 앱이 꺼져 있을 때 딥링크로 켜진 경우의 초기 URL이고,
 * listeners는 앱이 열려 있을 때 받는 'url' 이벤트의 구독자다.
 * Expo Router는 expo-linking을 처음 쓸 때 함수들을 복사해 두므로 테스트마다 spyOn으로 바꾸면
 * 두 번째 테스트부터 반영되지 않는다. 그래서 테스트 도구의 expo-linking 모킹을 파일을 불러올 때 한 번 바꿔 둔다.
 */
const os = { initialUrl: null as string | null, listeners: new Set<UrlListener>() };
Object.assign(jest.requireMock<typeof import('expo-linking')>('expo-linking'), {
  getLinkingURL: () => os.initialUrl,
  addEventListener: (_type: 'url', listener: UrlListener) => {
    os.listeners.add(listener);
    return { remove: () => os.listeners.delete(listener) };
  },
});

/** 앱이 열려 있을 때 OS가 딥링크를 넘긴다. */
async function sendDeepLink(url: string) {
  expect(os.listeners.size).toBeGreaterThan(0);
  await act(async () => os.listeners.forEach((listener) => listener({ url })));
}

/** 앱이 열려 있을 때 딥링크를 받는다. */
async function openDeepLink(url: string) {
  await renderRouter(routes);
  await sendDeepLink(url);
}

/** 테스트가 정한 때에 응답을 돌려준다. 늦게 도착하는 응답을 재현한다. */
function lateResponse() {
  let respond!: (response: Response) => void;
  const promise = new Promise<Response>((resolve) => {
    respond = resolve;
  });
  return { promise, arrive: (response: Response) => act(async () => respond(response)) };
}

/** 초대 화면 경로를 바로 연다. */
async function openInvite(path = `/join/${TOKEN}`) {
  await renderRouter(routes, { initialUrl: path });
}

async function submitNickname(nickname: string) {
  await fireEvent.changeText(screen.getByLabelText('닉네임'), nickname);
  await fireEvent.press(screen.getByRole('button', { name: '참여하기' }));
}

/**
 * 응답을 기다리지 않고 참여를 누른다. fireEvent는 핸들러가 돌려준 Promise(참여 요청)가 끝날 때까지 기다리므로
 * 응답이 늦게 오는 시나리오에서는 누른 결과의 화면 갱신만 반영하고 넘어간다.
 */
async function startJoin(nickname: string) {
  await fireEvent.changeText(screen.getByLabelText('닉네임'), nickname);
  await act(async () => {
    void fireEvent.press(screen.getByRole('button', { name: '참여하기' }));
  });
}

afterEach(() => {
  os.initialUrl = null;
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

  it.each([
    ['U+0085·U+3000·U+00A0·U+2029는 지운다', '\u0085\u3000지우\u00a0\u2029', '지우'],
    ['U+FEFF는 지우지 않는다', '\ufeff지\ufeff', '\ufeff지\ufeff'],
  ])(
    '닉네임 앞뒤 공백은 서버와 같은 유니코드 White_Space만 지운다(D38): %s',
    async (_case, nickname, sent) => {
      const requests = fakeFetch(BASE_URL, { [JOIN]: [jsonResponse(201, trip)] });
      await openInvite();

      await submitNickname(nickname);

      expect(requestLines(requests)).toEqual([JOIN]);
      expect(JSON.parse(String(requests[0].body))).toEqual({ nickname: sent });
    },
  );

  it('퍼센트 인코딩된 URL-safe 문자는 한 번 디코딩해 참여를 요청한다', async () => {
    const encodedToken = 'invite%2Dtoken%5F';
    const join = 'POST /v1/invites/invite-token_/join';
    const requests = fakeFetch(BASE_URL, { [join]: [jsonResponse(201, trip)] });
    await openDeepLink(`vamos://join/${encodedToken}`);

    await submitNickname('지우');

    expect(requestLines(requests)).toEqual([join]);
  });

  it.each([
    ['패딩 =', 'abc=', 'abc%3D'],
    ['인코딩한 패딩 =', 'abc%3D', 'abc%3D'],
    ['마침표와 물결표', 'a.b~c', 'a.b~c'],
  ])(
    '앱은 토큰 형식을 해석하지 않으므로 경로에 안전한 새 형식(%s)도 참여를 요청한다(api.md 6.3)',
    async (_case, token, sent) => {
      const join = `POST /v1/invites/${sent}/join`;
      const requests = fakeFetch(BASE_URL, { [join]: [jsonResponse(201, trip)] });
      await openDeepLink(`vamos://join/${token}`);

      await submitNickname('지우');

      expect(requestLines(requests)).toEqual([join]);
    },
  );

  it.each(['a%2Fb%3Fc', 'invite-token%20', 'a%252Fb', 'invite%252Dtoken', 'a%01b', 'a%5Cb'])(
    '경로를 나누거나 이중 인코딩·공백·제어 문자가 든 토큰은 참여 요청 없이 만료로 안내한다 (%s)',
    async (token) => {
      const requests = fakeFetch(BASE_URL);
      await openDeepLink(`vamos://join/${token}`);

      expect(screen.getByRole('alert')).toHaveTextContent(
        /^만료된 초대예요\. 방장에게 새 초대 링크를 요청해 주세요\.$/,
      );
      expect(screen.queryByLabelText('닉네임')).toBeNull();
      expect(requests).toHaveLength(0);
      await fireEvent.press(screen.getByRole('button', { name: '처음 화면으로' }));
      expect(screen).toHavePathname('/');
    },
  );

  it('다른 화면 위에 열린 만료 초대에서 처음 화면으로 가면 쌓인 화면을 정리한다', async () => {
    await renderRouter({
      _layout: () => <Stack />,
      ...routes,
      other: () => <Text>다른 화면</Text>,
    });
    await act(async () => router.push('/other'));
    await sendDeepLink('vamos://join/a%252Fb');
    expect(screen.getByRole('alert')).toHaveTextContent(/^만료된 초대예요/);

    await fireEvent.press(screen.getByRole('button', { name: '처음 화면으로' }));

    expect(screen).toHavePathname('/');
    expect(router.canGoBack()).toBe(false);
  });

  it('앱이 꺼진 상태에서 받은 초기 딥링크가 닉네임 입력 화면을 연다', async () => {
    os.initialUrl = `vamos://join/${TOKEN}`;
    // renderRouter는 initialUrl을 주지 않으면 '/'를 시작 경로로 고정하므로, null을 넘겨
    // 기기처럼 getLinkingURL()이 돌려준 초기 URL로 시작 화면을 정하게 한다.
    await renderRouter(routes, { initialUrl: null });

    expect(screen).toHavePathname(`/join/${TOKEN}`);
    expect(screen.getByLabelText('닉네임')).toBeOnTheScreen();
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
    ['서버가 지우는 U+0085를 지우면 1자', '\u0085지'],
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
    ['서버가 지우지 않는 U+FEFF를 포함해 2자', '\ufeff지'],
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
    // 화면 제목처럼 보이지 않게 오류 안내 상자의 글자로 그린다.
    expect(screen.getByRole('alert')).toHaveStyle({ ...typography.body, color: colors.accentText });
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

  it('글자 수가 맞는 닉네임을 서버가 거절하면(422) 길이 규칙 대신 입력값 확인을 입력란에 안내한다', async () => {
    fakeFetch(BASE_URL, {
      [JOIN]: [
        jsonResponse(422, {
          error: { code: 'INVALID_INPUT', message: '입력값을 확인해 주세요.', field: 'nickname' },
        }),
      ],
    });
    await openInvite();

    await submitNickname('지우');

    expect(screen.getByText('입력값을 확인해 주세요.')).toBeOnTheScreen();
    expect(screen.queryByText('닉네임을 2~12자로 입력해 주세요.')).toBeNull();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it.each(['\u0000', '\t', '\n', '\u001f', '\u007f'])(
    '제어 문자 %j가 든 닉네임은 서버처럼 거절하고 요청하지 않는다 (api.md 7.9)',
    async (control) => {
      const requests = fakeFetch(BASE_URL);
      await openInvite();

      await submitNickname(`지${control}우`);

      expect(screen.getByText('닉네임에 쓸 수 없는 문자가 있어요.')).toBeOnTheScreen();
      expect(requests).toHaveLength(0);
    },
  );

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

  it('참여 요청 중 뒤로 가면 늦게 온 201이 이전 화면을 여행방으로 바꾸지 않는다', async () => {
    const late = lateResponse();
    fakeFetch(BASE_URL, { [JOIN]: [late.promise] });
    await openInvite('/');
    await act(async () => router.push(`/join/${TOKEN}`));

    await startJoin('지우');
    await act(async () => router.back());
    expect(screen).toHavePathname('/');
    await late.arrive(jsonResponse(201, trip));

    expect(screen).toHavePathname('/');
    expect(screen.getByText('여행방 목록')).toBeOnTheScreen();
  });

  it('참여 요청 중 초대 B를 열면 초대 A의 늦은 201이 B 화면을 바꾸지 않는다', async () => {
    const late = lateResponse();
    const requests = fakeFetch(BASE_URL, {
      [JOIN]: [late.promise],
      'POST /v1/invites/invite-b/join': [jsonResponse(201, { ...trip, trip_id: 'trip-b' })],
    });
    await openInvite();

    await startJoin('지우');
    await sendDeepLink('vamos://join/invite-b');
    expect(screen).toHavePathname('/join/invite-b');
    await late.arrive(jsonResponse(201, trip));

    expect(screen).toHavePathname('/join/invite-b');
    // 초대 A 화면은 B 아래에 남아 있다. 보이는 B 화면의 입력란과 버튼으로 참여한다.
    await fireEvent.changeText(screen.getAllByLabelText('닉네임').at(-1)!, '서윤');
    await fireEvent.press(screen.getAllByRole('button', { name: '참여하기' }).at(-1)!);
    expect(requestLines(requests)).toEqual([JOIN, 'POST /v1/invites/invite-b/join']);
    expect(screen).toHavePathname('/trips/trip-b');
  });

  it('참여 요청 중 같은 화면의 초대 토큰이 바뀌면 이전 토큰의 늦은 응답을 버린다', async () => {
    const late = lateResponse();
    fakeFetch(BASE_URL, { [JOIN]: [late.promise] });
    await openInvite();

    await startJoin('지우');
    await act(async () => router.setParams({ token: 'invite-b' }));
    await late.arrive(jsonResponse(201, trip));

    expect(screen).toHavePathname('/join/invite-b');
    expect(screen.getByLabelText('닉네임')).toHaveDisplayValue('');
    expect(screen.getByRole('button', { name: '참여하기' })).toBeEnabled();
  });
});
