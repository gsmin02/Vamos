import { useFocusEffect, useNavigation } from 'expo-router';
import { useCallback, useRef } from 'react';

/**
 * 늦게 도착한 응답을 가려낸다. begin()으로 요청을 시작하고, 돌려받은 함수가 true일 때만 응답을 반영한다.
 * 새 요청을 시작했거나 화면이 포커스를 잃거나 언마운트되면 false다.
 */
export function useLatestRequest(): () => () => boolean {
  const navigation = useNavigation();
  const latest = useRef(0);

  useFocusEffect(
    useCallback(() => {
      return () => {
        latest.current += 1;
      };
    }, []),
  );

  return useCallback(() => {
    const id = ++latest.current;
    return () => latest.current === id && navigation.isFocused();
  }, [navigation]);
}
