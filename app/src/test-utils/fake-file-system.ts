// expo-file-system의 File과 Paths를 메모리 파일 목록으로 바꾼다.
// 테스트 파일에서 다음처럼 쓴다.
// jest.mock('expo-file-system', () => jest.requireActual('@/test-utils/fake-file-system'));
// 앱을 지웠다가 다시 설치한 기기를 흉내 내려면 createFileSystem()으로 빈 파일 목록을 새로 만든다.

export function createFileSystem() {
  const files = new Map<string, string>();

  class File {
    uri: string;

    constructor(...parts: (string | { uri: string })[]) {
      this.uri = parts.map((part) => (typeof part === 'string' ? part : part.uri)).join('/');
    }

    get exists(): boolean {
      return files.has(this.uri);
    }

    /** 실제 File.create()처럼 이미 있는 파일이면 던진다. */
    create(): void {
      if (this.exists) {
        throw new Error(`이미 있는 파일: ${this.uri}`);
      }
      files.set(this.uri, '');
    }

    textSync(): string {
      const value = files.get(this.uri);
      if (value === undefined) {
        throw new Error(`없는 파일: ${this.uri}`);
      }
      return value;
    }

    writeSync(value: string): void {
      files.set(this.uri, value);
    }

    moveSync(destination: File, options?: { overwrite?: boolean }): void {
      if (destination.exists && !options?.overwrite) {
        throw new Error(`이미 있는 파일: ${destination.uri}`);
      }
      const value = this.textSync();
      files.set(destination.uri, value);
      this.delete();
      this.uri = destination.uri;
    }

    delete(): void {
      files.delete(this.uri);
    }
  }

  return { File, Paths: { document: { uri: 'file:///document' } } };
}

export const { File, Paths } = createFileSystem();
