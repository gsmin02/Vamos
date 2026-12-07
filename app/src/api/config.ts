// 바모스 서버 주소는 app/.env의 EXPO_PUBLIC_API_BASE_URL에서 읽는다(app/.env.example 참고).
// EXPO_PUBLIC_ 값은 앱 번들에 그대로 들어가므로 외부 API 키 같은 비밀값은 환경 변수로 받지 않는다(NFR-004).
const LOCAL_API_BASE_URL = 'http://localhost:8000';

export function apiBaseUrl(): string {
  // 빌드는 process.env.EXPO_PUBLIC_... 표현을 값으로 바꾸므로 그 표현을 그대로 읽는다.
  // 끝의 /를 먼저 떼어 슬래시뿐인 값도 비어 있는 것으로 본다.
  const configured = (process.env.EXPO_PUBLIC_API_BASE_URL ?? '').trim().replace(/\/+$/, '');
  return configured || LOCAL_API_BASE_URL;
}
