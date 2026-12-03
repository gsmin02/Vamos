// expo-secure-store를 메모리 저장소로 바꾼다. 테스트 파일에서 다음처럼 쓴다.
// jest.mock('expo-secure-store', () => jest.requireActual('@/test-utils/fake-secure-store'));
// 테스트는 실제 함수와 같은 이름의 함수로 값을 넣고 확인한다.

const items = new Map<string, string>();

export async function getItemAsync(key: string): Promise<string | null> {
  return items.get(key) ?? null;
}

export async function setItemAsync(key: string, value: string): Promise<void> {
  items.set(key, value);
}

export async function deleteItemAsync(key: string): Promise<void> {
  items.delete(key);
}
