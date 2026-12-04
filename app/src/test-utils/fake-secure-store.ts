// expo-secure-store를 메모리 저장소로 바꾼다. 테스트 파일에서 다음처럼 쓴다.
// jest.mock('expo-secure-store', () => jest.requireActual('@/test-utils/fake-secure-store'));
// 테스트는 실제 함수와 같은 이름의 함수로 값을 넣고 확인한다.
// 앱을 다시 켜도 남는 저장소가 필요하면 createSecureStore()로 기기마다 하나씩 만든다.

export function createSecureStore() {
  const items = new Map<string, string>();
  return {
    items,
    async getItemAsync(key: string): Promise<string | null> {
      return items.get(key) ?? null;
    },
    async setItemAsync(key: string, value: string): Promise<void> {
      items.set(key, value);
    },
    async deleteItemAsync(key: string): Promise<void> {
      items.delete(key);
    },
  };
}

export const { items, getItemAsync, setItemAsync, deleteItemAsync } = createSecureStore();
