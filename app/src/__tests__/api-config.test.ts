import { apiBaseUrl } from '@/api/config';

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

  it('값이 없거나 비어 있으면 로컬 서버 주소를 쓴다', () => {
    setApiBaseUrlEnv(undefined);
    expect(apiBaseUrl()).toBe('http://localhost:8000');

    setApiBaseUrlEnv('');
    expect(apiBaseUrl()).toBe('http://localhost:8000');
  });
});
