/**
 * @jest-environment node
 */
// 테스트는 Node에서 돈다. tsconfig의 types에 node를 넣으면 앱 코드에도 Node 전역 타입이 들어가므로, 여기서 쓰는 형만 적는다.
declare const __dirname: string;
// eslint-disable-next-line @typescript-eslint/no-require-imports
const { execFileSync } = require('child_process') as {
  execFileSync(
    file: string,
    args: string[],
    options: { cwd: string; encoding: 'utf8'; env: Record<string, string | undefined> },
  ): string;
};
// 테스트를 돌리는 Node 실행 파일
const { execPath } = process as unknown as { execPath: string };

const APP_ROOT = `${__dirname}/../..`;
const BUNDLE_ID = 'io.github.gsmin02.vamos';
const APP_GROUP_ID = `group.${BUNDLE_ID}`;

type XmlNode = { $?: Record<string, string> };
type IntentFilter = { action?: XmlNode[]; category?: XmlNode[]; data?: XmlNode[] };
type Activity = XmlNode & { 'intent-filter'?: IntentFilter[] };
type PluginEntry = string | [string, Record<string, unknown>];

type IntrospectedConfig = {
  ios: { bundleIdentifier: string };
  android: { package: string };
  plugins: PluginEntry[];
  _internal: {
    modResults: {
      ios: {
        entitlements: Record<string, string[]>;
        infoPlist: Record<string, unknown>;
      };
      android: {
        manifest: {
          manifest: { application: { activity: Activity[] }[]; 'uses-permission'?: XmlNode[] };
        };
      };
    };
  };
};

// Expo introspection은 플러그인 입력과 본 앱의 설정을 읽는다. iOS 공유 확장 파일은 prebuild에서 생성해 확인한다.
function introspectAppConfig(): IntrospectedConfig {
  const output = execFileSync(
    execPath,
    [`${APP_ROOT}/node_modules/expo/bin/cli`, 'config', '--type', 'introspect', '--json'],
    {
      cwd: APP_ROOT,
      encoding: 'utf8',
      env: { ...process.env, CI: '1', EXPO_NO_TELEMETRY: '1', EXPO_OFFLINE: '1' },
    },
  );
  return JSON.parse(output) as IntrospectedConfig;
}

function names(nodes: XmlNode[] | undefined, attribute: string): string[] {
  return (nodes ?? []).map((node) => node.$?.[attribute] ?? '');
}

function pluginOptions(config: IntrospectedConfig, pluginName: string): Record<string, unknown> {
  const entry = config.plugins.find(
    (plugin) => (typeof plugin === 'string' ? plugin : plugin[0]) === pluginName,
  );
  return Array.isArray(entry) ? entry[1] : {};
}

describe('공유 수신 설정', () => {
  let config: IntrospectedConfig;

  beforeAll(() => {
    config = introspectAppConfig();
  }, 60_000);

  it('Android 매니페스트의 MainActivity에 SEND·text/plain 인텐트 필터가 있다', () => {
    const [application] = config._internal.modResults.android.manifest.manifest.application;
    const mainActivity = application.activity.find(
      (activity) => activity.$?.['android:name'] === '.MainActivity',
    );

    const acceptsTextShare = (mainActivity?.['intent-filter'] ?? []).some(
      (filter) =>
        names(filter.action, 'android:name').includes('android.intent.action.SEND') &&
        names(filter.category, 'android:name').includes('android.intent.category.DEFAULT') &&
        names(filter.data, 'android:mimeType').includes('text/plain'),
    );
    expect(acceptsTextShare).toBe(true);
  });

  it('iOS 본 앱의 entitlements와 Info.plist에 같은 App Group이 있다', () => {
    const { entitlements, infoPlist } = config._internal.modResults.ios;

    expect(entitlements['com.apple.security.application-groups']).toEqual([APP_GROUP_ID]);
    expect(infoPlist.ExpoShareIntoAppGroupId).toBe(APP_GROUP_ID);
  });

  it('expo-sharing의 iOS 플러그인 입력이 확장을 켜고 텍스트와 링크 1개를 허용한다', () => {
    expect(pluginOptions(config, 'expo-sharing')).toMatchObject({
      ios: {
        enabled: true,
        activationRule: { supportsText: true, supportsWebUrlWithMaxCount: 1 },
      },
    });
  });

  it('iOS 번들 ID와 Android 패키지 이름이 같다', () => {
    expect(config.ios.bundleIdentifier).toBe(BUNDLE_ID);
    expect(config.android.package).toBe(BUNDLE_ID);
  });
});

describe('스크린샷 고르기 설정 (D49)', () => {
  let config: IntrospectedConfig;

  beforeAll(() => {
    config = introspectAppConfig();
  }, 60_000);

  it('iOS 사진 보관함 권한 문구는 한국어이고, 쓰지 않는 카메라·마이크 권한 문구는 없다', () => {
    const { infoPlist } = config._internal.modResults.ios;

    expect(infoPlist.NSPhotoLibraryUsageDescription).toBe(
      '장소명이 보이는 스크린샷을 고르려면 사진 보관함에 접근해야 해요.',
    );
    expect(infoPlist).not.toHaveProperty('NSCameraUsageDescription');
    expect(infoPlist).not.toHaveProperty('NSMicrophoneUsageDescription');
  });

  it('Android 매니페스트는 쓰지 않는 카메라·녹음 권한을 빼도록 막는다', () => {
    const permissions = config._internal.modResults.android.manifest.manifest['uses-permission'];
    const removed = (permissions ?? [])
      .filter((node) => node.$?.['tools:node'] === 'remove')
      .map((node) => node.$?.['android:name']);
    const requested = (permissions ?? [])
      .filter((node) => node.$?.['tools:node'] !== 'remove')
      .map((node) => node.$?.['android:name']);

    expect(removed).toEqual(
      expect.arrayContaining(['android.permission.CAMERA', 'android.permission.RECORD_AUDIO']),
    );
    expect(requested).not.toContain('android.permission.CAMERA');
    expect(requested).not.toContain('android.permission.RECORD_AUDIO');
  });
});
