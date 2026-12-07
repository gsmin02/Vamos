import { apiBaseUrl } from '@/api/config';

// 테스트는 Node에서 돈다. tsconfig의 types에 node를 넣으면 앱 코드에도 Node 전역 타입이 들어가므로, 여기서 쓰는 함수의 형만 적는다.
declare const __dirname: string;
// eslint-disable-next-line @typescript-eslint/no-require-imports
const { readdirSync, readFileSync } = require('fs') as {
  readdirSync(dir: string, options: { recursive: true; encoding: 'utf8' }): string[];
  readFileSync(file: string, encoding: 'utf8'): string;
};

const APP_DIR = `${__dirname}/../..`;
const SRC_DIR = `${APP_DIR}/src`;
const DOCS_DIR = `${APP_DIR}/../docs`;

const originalValue = process.env.EXPO_PUBLIC_API_BASE_URL;

function setApiBaseUrlEnv(value: string | undefined): void {
  // process.env에 undefined를 넣으면 문자열 "undefined"가 되므로 지운다.
  if (value === undefined) {
    delete process.env.EXPO_PUBLIC_API_BASE_URL;
  } else {
    process.env.EXPO_PUBLIC_API_BASE_URL = value;
  }
}

afterEach(() => {
  setApiBaseUrlEnv(originalValue);
});

describe('API 기본 주소', () => {
  it('EXPO_PUBLIC_API_BASE_URL의 서버 주소를 쓴다', () => {
    setApiBaseUrlEnv('https://vamos-dev.example.com');

    expect(apiBaseUrl()).toBe('https://vamos-dev.example.com');
  });

  it('주소 끝의 /는 떼어 경로를 붙일 때 //가 생기지 않게 한다', () => {
    setApiBaseUrlEnv('http://10.0.2.2:8000/');

    expect(apiBaseUrl()).toBe('http://10.0.2.2:8000');
  });

  it('앞뒤 공백을 지운 뒤 끝의 /를 뗀다', () => {
    setApiBaseUrlEnv(' https://vamos-dev.example.com/ \n');

    expect(apiBaseUrl()).toBe('https://vamos-dev.example.com');
  });

  it('공백뿐인 값은 비어 있는 것으로 보고 로컬 서버 주소를 쓴다', () => {
    setApiBaseUrlEnv('   ');

    expect(apiBaseUrl()).toBe('http://localhost:8000');
  });

  it.each(['/', ' / ', '///'])(
    '슬래시뿐인 값 %j은 비어 있는 것으로 보고 로컬 서버 주소를 쓴다',
    (value) => {
      setApiBaseUrlEnv(value);

      expect(apiBaseUrl()).toBe('http://localhost:8000');
    },
  );

  it('값이 없거나 비어 있으면 로컬 서버 주소를 쓴다', () => {
    setApiBaseUrlEnv(undefined);
    expect(apiBaseUrl()).toBe('http://localhost:8000');

    setApiBaseUrlEnv('');
    expect(apiBaseUrl()).toBe('http://localhost:8000');
  });
});

describe('앱 번들의 환경 변수(NFR-004)', () => {
  // 빌드는 코드가 읽는 EXPO_PUBLIC_ 변수의 값만 번들에 넣는다. 그래서 읽는 변수가 서버 주소 하나면 외부 API 키가 번들에 들어가지 않는다.
  it('앱 코드가 읽는 EXPO_PUBLIC_ 변수는 서버 주소 하나다', () => {
    const appSource = readdirSync(SRC_DIR, { recursive: true, encoding: 'utf8' })
      .filter((file) => /\.tsx?$/.test(file) && !/__tests__|test-utils/.test(file))
      .map((file) => readFileSync(`${SRC_DIR}/${file}`, 'utf8'))
      .join('\n');

    expect([...new Set(appSource.match(/EXPO_PUBLIC_\w+/g))]).toEqual(['EXPO_PUBLIC_API_BASE_URL']);
  });

  it('.env.example에는 서버 주소 하나만 둔다', () => {
    const example = readFileSync(`${APP_DIR}/.env.example`, 'utf8');

    expect([...example.matchAll(/^(\w+)=/gm)].map(([, name]) => name)).toEqual([
      'EXPO_PUBLIC_API_BASE_URL',
    ]);
  });
});

it.each(['plan.md', 'README.md'])(
  '%s의 A-01 범위는 JSON API와 브라우저 HTML 경로를 구분한다',
  (file) => {
    const doc = readFileSync(`${DOCS_DIR}/${file}`, 'utf8');
    const section = doc.split(/^#{3,4} A-01 앱 기반.*$/m)[1]?.split(/^#{3,4} /m)[0];

    expect(section).toMatch(/JSON.*GET \/i\/\{invite_token\}.*브라우저.*HTML/);
  },
);
