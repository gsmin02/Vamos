import { useCallback, useEffect, useRef } from 'react';

/**
 * 늦게 도착한 응답을 가려낸다. begin()으로 요청을 시작하고, 돌려받은 함수가 true일 때만 응답을 반영한다.
 * 같은 화면에서 새 요청을 시작했거나 화면이 사라졌으면 false다.
 */
export function useLatestRequest(): () => () => boolean {
  const tracker = useRef({ latest: 0, mounted: true });

  useEffect(() => {
    const current = tracker.current;
    current.mounted = true;
    return () => {
      current.mounted = false;
    };
  }, []);

  return useCallback(() => {
    const current = tracker.current;
    const id = ++current.latest;
    return () => current.mounted && current.latest === id;
  }, []);
}
