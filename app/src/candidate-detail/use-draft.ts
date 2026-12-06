import { useState } from 'react';

/**
 * 서버 값으로 시작하는 입력 초안. 백그라운드 재조회로 서버 값이 바뀌면
 * 사용자가 손대지 않은 초안만 새 값으로 맞추고, 손댄 초안은 그대로 둔다.
 */
export function useDraft<T>(server: T, same: (a: T, b: T) => boolean = Object.is) {
  const [base, setBase] = useState(server);
  const [draft, setDraft] = useState(server);

  // 이전 렌더링의 값과 비교해 렌더링 중에 상태를 맞추는 React 권장 방식이다.
  if (!same(base, server)) {
    setBase(server);
    if (same(draft, base)) setDraft(server);
  }

  return [draft, setDraft] as const;
}
