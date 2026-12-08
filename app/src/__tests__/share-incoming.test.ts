import { File, Paths } from 'expo-file-system';
import { clearSharedPayloads, getSharedPayloads, type SharePayload } from 'expo-sharing';

import { redirectSystemPath } from '@/app/+native-intent';
import { takeIncomingShare, toIncomingShare } from '@/share/incoming';
import { readOutbox } from '@/share/outbox';

jest.mock('expo-sharing', () => ({
  getSharedPayloads: jest.fn(() => []),
  clearSharedPayloads: jest.fn(),
}));
jest.mock('expo-secure-store', () => jest.requireActual('@/test-utils/fake-secure-store'));
jest.mock('expo-file-system', () => jest.requireActual('@/test-utils/fake-file-system'));
jest.mock('expo-network', () => ({ addNetworkStateListener: () => ({ remove() {} }) }));

const LINK = 'https://naver.me/xXxXxXxX';

function text(value: string): SharePayload {
  return { value, shareType: 'text', mimeType: 'text/plain' };
}

function url(value: string): SharePayload {
  return { value, shareType: 'url', mimeType: 'text/plain' };
}

/** 보관함에 넣은 받은 값의 요청 ID. */
const RECEIVED = { requestId: expect.any(String) };

beforeEach(() => {
  jest.mocked(getSharedPayloads).mockReset().mockReturnValue([]);
  jest.mocked(clearSharedPayloads).mockReset();
  new File(Paths.document, 'vamos.share-outbox.tmp.json').delete();
  new File(Paths.document, 'vamos.share-outbox.backup.json').delete();
  new File(Paths.document, 'vamos.share-outbox.json').writeSync('[]');
});

afterEach(() => {
  jest.restoreAllMocks();
});

describe('공유 메뉴 주소 연결', () => {
  it.each(['vamos://expo-sharing', 'vamos://expo-sharing?from=ios', 'vamos://expo-sharing/#share'])(
    '%s는 S5 공유 받기로 보낸다',
    (path) => {
      expect(redirectSystemPath({ path, initial: true })).toBe('/share');
      expect(redirectSystemPath({ path, initial: false })).toBe('/share');
    },
  );

  it.each([
    'vamos://join/token-1',
    '/share',
    '/',
    'vamos://expo-sharing-other',
    'https://expo-sharing/trips/1',
    'vamos://expo-sharing/other',
  ])('%s는 그대로 둔다', (path) => {
    expect(redirectSystemPath({ path, initial: false })).toBe(path);
  });
});

describe('받은 값 정리', () => {
  it('링크로 받으면 링크를 쓰고, 같이 받은 글은 단서로 남긴다', () => {
    expect(toIncomingShare([url(` ${LINK} `)])).toEqual({ url: LINK, text: null });
    expect(toIncomingShare([url(LINK), text('해운대 ○○커피')])).toEqual({
      url: LINK,
      text: '해운대 ○○커피',
    });
    expect(toIncomingShare([text(LINK), url(LINK)])).toEqual({ url: LINK, text: null });
  });

  it('글로 받으면 링크를 찾지 않고 글 전체를 남긴다', () => {
    expect(toIncomingShare([text('[네이버 지도]\n○○커피\n'), text(LINK)])).toEqual({
      url: null,
      text: `[네이버 지도]\n○○커피\n\n${LINK}`,
    });
  });

  it('글과 링크가 없으면 받은 것이 없다', () => {
    expect(toIncomingShare([])).toBeNull();
    expect(toIncomingShare([text('  '), url('')])).toBeNull();
    expect(
      toIncomingShare([{ value: 'file:///a.png', shareType: 'image', mimeType: 'image/png' }]),
    ).toBeNull();
  });
});

describe('받은 값 꺼내기', () => {
  it('한 번 꺼낸 값은 기기에서 지워 다시 채우지 않는다', () => {
    jest.mocked(getSharedPayloads).mockReturnValueOnce([url(LINK)]);

    expect(takeIncomingShare()).toEqual({ url: LINK, text: null, ...RECEIVED });
    expect(clearSharedPayloads).toHaveBeenCalledTimes(1);
    expect(takeIncomingShare()).toBeNull();
    expect(clearSharedPayloads).toHaveBeenCalledTimes(1);
  });

  it('받은 값을 읽지 못하는 플랫폼에서는 받은 것이 없다', () => {
    jest.mocked(getSharedPayloads).mockImplementation(() => {
      throw new Error('Receiving share payloads is not supported on web.');
    });

    expect(takeIncomingShare()).toBeNull();
    expect(clearSharedPayloads).not.toHaveBeenCalled();
  });

  it('지우기에 실패해도 받은 값은 돌려준다', () => {
    jest.mocked(getSharedPayloads).mockReturnValueOnce([text('○○커피')]);
    jest.mocked(clearSharedPayloads).mockImplementation(() => {
      throw new Error('clear failed');
    });

    expect(takeIncomingShare()).toEqual({ url: null, text: '○○커피', ...RECEIVED });
  });

  it('지우기에 실패한 값은 재시도하되 입력에 다시 적용하지 않는다', () => {
    const received = text('다시 지울 장소');
    jest.mocked(getSharedPayloads).mockReturnValue([received]);
    jest.mocked(clearSharedPayloads).mockImplementationOnce(() => {
      throw new Error('clear failed');
    });

    expect(takeIncomingShare()).toEqual({ url: null, text: received.value, ...RECEIVED });
    expect(takeIncomingShare()).toBeNull();
    expect(clearSharedPayloads).toHaveBeenCalledTimes(2);
    expect(readOutbox().items).toHaveLength(1);
    expect(takeIncomingShare()).toEqual({ url: null, text: received.value, ...RECEIVED });
  });

  it('받은 값은 여행방을 정하지 않은 요청으로 기기 보관함에 넣은 뒤에 OS 저장소에서 지운다 (NFR-002)', () => {
    jest.mocked(getSharedPayloads).mockReturnValueOnce([url(LINK), text('해운대 ○○커피')]);
    let keptBeforeClear: unknown;
    jest.mocked(clearSharedPayloads).mockImplementation(() => {
      keptBeforeClear = readOutbox().items;
    });

    const incoming = takeIncomingShare();

    const kept = { client_request_id: incoming?.requestId, trip_id: null, url: LINK };
    expect(keptBeforeClear).toEqual([{ ...kept, text: '해운대 ○○커피' }]);
    expect(readOutbox().items).toEqual([{ ...kept, text: '해운대 ○○커피' }]);
  });

  it('보관함에 넣지 못하면 OS 저장소에서 지우지 않고 받은 값만 돌려준다', () => {
    const received = text('보관하지 못한 장소');
    jest.mocked(getSharedPayloads).mockReturnValue([received]);
    const write = jest.spyOn(File.prototype, 'writeSync').mockImplementation(() => {
      throw new Error('disk full');
    });

    expect(takeIncomingShare()).toEqual({ url: null, text: received.value, requestId: null });
    expect(clearSharedPayloads).not.toHaveBeenCalled();
    // 같은 값은 입력에 다시 채우지 않고, 앱을 다시 켜면 OS 저장소에서 다시 받는다.
    write.mockRestore();
    expect(takeIncomingShare()).toBeNull();
    expect(clearSharedPayloads).not.toHaveBeenCalled();
    expect(readOutbox().items).toEqual([]);
  });
});
