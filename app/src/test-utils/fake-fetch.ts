// 테스트에서 fetch를 가짜 서버로 바꾼다. 받은 요청을 기록하고, "메서드 경로"마다 준비한 응답을 차례로 돌려준다.
// 준비하지 않은 요청에는 599를 돌려준다. 테스트는 기록한 요청 목록으로 어떤 요청이 갔는지 확인한다.
// 응답 자리에 Promise를 넣으면 테스트가 그 Promise를 풀 때 응답이 도착한다(늦게 오는 응답 재현).

export type RecordedRequest = {
  method: string;
  /** baseUrl을 뗀 경로와 쿼리. 다른 주소로 간 요청은 전체 주소다. */
  path: string;
  /** 헤더 이름은 소문자다. */
  headers: Record<string, string>;
  body: BodyInit | null | undefined;
};

export function jsonResponse(
  status: number,
  body: unknown,
  headers: Record<string, string> = {},
): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  });
}

export function fakeFetch(
  baseUrl: string,
  routes: Record<string, (Response | Promise<Response> | Error)[]> = {},
): RecordedRequest[] {
  const requests: RecordedRequest[] = [];
  jest.spyOn(globalThis, 'fetch').mockImplementation(async (input, init = {}) => {
    const url = String(input);
    const request: RecordedRequest = {
      method: init.method ?? 'GET',
      path: url.startsWith(baseUrl) ? url.slice(baseUrl.length) : url,
      headers: Object.fromEntries(new Headers(init.headers).entries()),
      body: init.body,
    };
    requests.push(request);
    const response = routes[`${request.method} ${request.path}`]?.shift();
    if (response instanceof Error) {
      throw response;
    }
    return response ?? new Response('준비하지 않은 요청', { status: 599 });
  });
  return requests;
}

/** 기록한 요청을 "메서드 경로" 목록으로 바꾼다. */
export function requestLines(requests: RecordedRequest[]): string[] {
  return requests.map(({ method, path }) => `${method} ${path}`);
}
