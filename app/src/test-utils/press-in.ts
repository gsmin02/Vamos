import { fireEvent } from '@testing-library/react-native';

type Element = Parameters<typeof fireEvent>[0];

/** Pressable이 누름의 시작과 끝을 알아채는 네이티브 터치 이벤트. */
function touchEvent(registrationName: string) {
  return {
    dispatchConfig: { registrationName },
    nativeEvent: {
      changedTouches: [],
      identifier: 0,
      locationX: 0,
      locationY: 0,
      pageX: 0,
      pageY: 0,
      target: 0,
      timestamp: Date.now(),
      touches: [],
    },
    currentTarget: { measure: () => undefined },
    persist: () => undefined,
  };
}

/** 손가락을 대고 있는 상태로 만든다. 누름 표시가 그려지는 시점이다. */
export function pressIn(element: Element) {
  return fireEvent(element, 'responderGrant', touchEvent('onResponderGrant'));
}

/** 손가락을 뗀다. */
export function pressOut(element: Element) {
  return fireEvent(element, 'responderRelease', touchEvent('onResponderRelease'));
}
