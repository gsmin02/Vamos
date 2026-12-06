// 앱 번들 비밀 정보 검사 스크립트를 실제 CLI로 실행해 종료 코드와 출력을 확인한다(NFR-004).
const { spawnSync } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');

const SCRIPT = path.join(__dirname, 'check-bundle-secrets.js');

// 비밀 정보 검사 도구(gitleaks)와 GitHub push protection이 이 파일을 잡지 않도록
// 가짜 키는 실행할 때 접두사 조각과 반복 문자열을 이어 붙여 만든다.
const join = (...parts) => parts.join('');
const FAKE = {
  anthropicKey: join('sk-', 'ant-', 'api03-', 'A1'.repeat(16)),
  googleKey: join('AI', 'za', 'B2'.repeat(17), 'C'),
  githubToken: join('gh', 'p_', 'C3'.repeat(18)),
  awsKeyId: join('AK', 'IA', 'D4'.repeat(8)),
  kakaoHeader: join('Kakao', 'AK ', '0a'.repeat(16)),
  privateKey: join('-----BEGIN ', 'RSA PRIVATE', ' KEY-----\nMIIEow'),
  databaseUrl: join('postgresql+psycopg://', 'vamos:', 's3cr3t', '@db.example.com:5432/vamos'),
};

let bundleDir;

beforeEach(() => {
  bundleDir = fs.mkdtempSync(path.join(os.tmpdir(), 'vamos-bundle-'));
});

afterEach(() => {
  fs.rmSync(bundleDir, { recursive: true, force: true });
});

function writeBundleFile(relativePath, content) {
  const file = path.join(bundleDir, relativePath);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, content);
}

function writeCleanBundle() {
  writeBundleFile(
    '_expo/static/js/web/entry-0123.js',
    'var e="http://localhost:8000";console.log(process.env.EXPO_PUBLIC_API_BASE_URL||e);',
  );
  writeBundleFile(
    '_expo/static/js/ios/entry-4567.hbc',
    Buffer.concat([Buffer.from([0xc6, 0x1f, 0xbc, 0x03]), Buffer.from('INVALID_INPUT\0')]),
  );
  writeBundleFile('metadata.json', '{"version":0,"bundler":"metro"}');
  writeBundleFile('assets/0a1b2c', Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a]));
}

function runCheck(...args) {
  return spawnSync(process.execPath, [SCRIPT, ...args], { encoding: 'utf8' });
}

describe('check-bundle-secrets', () => {
  test('비밀값이 없는 번들은 통과한다', () => {
    writeCleanBundle();

    const result = runCheck(bundleDir);

    expect(result.status).toBe(0);
    expect(result.stdout).toContain('4개 파일');
  });

  test.each([
    ['Anthropic API 키', FAKE.anthropicKey],
    ['Google API 키', FAKE.googleKey],
    ['GitHub 토큰', FAKE.githubToken],
    ['AWS 액세스 키 ID', FAKE.awsKeyId],
    ['Kakao REST API 인증 헤더', FAKE.kakaoHeader],
    ['개인 키', FAKE.privateKey],
    ['자격 증명이 든 DB 주소', FAKE.databaseUrl],
  ])('%s 형식이 들어 있으면 실패한다', (rule, secret) => {
    writeCleanBundle();
    writeBundleFile('_expo/static/js/web/leak-89ab.js', `var k=${JSON.stringify(secret)};`);

    const result = runCheck(bundleDir);

    expect(result.status).toBe(1);
    expect(result.stderr).toContain(rule);
    expect(result.stderr).toContain(path.join('_expo', 'static', 'js', 'web', 'leak-89ab.js'));
    // 발견한 값은 로그에 남기지 않는다.
    expect(result.stderr).not.toContain(secret);
  });

  test.each([
    'ANTHROPIC_API_KEY',
    'KAKAO_REST_API_KEY',
    'CLOVA_OCR_SECRET',
    'DATABASE_URL',
    'GOOGLE_APPLICATION_CREDENTIALS',
  ])('서버 비밀 환경 변수명 %s가 들어 있으면 실패한다', (name) => {
    writeCleanBundle();
    writeBundleFile('_expo/static/js/android/entry-cdef.js', `var v=process.env.${name};`);

    const result = runCheck(bundleDir);

    expect(result.status).toBe(1);
    expect(result.stderr).toContain('서버 비밀 환경 변수명');
  });

  test('Hermes 바이트코드 안의 문자열도 검사한다', () => {
    writeCleanBundle();
    writeBundleFile(
      '_expo/static/js/android/entry-cdef.hbc',
      Buffer.concat([
        Buffer.from([0xc6, 0x1f, 0xbc, 0x03, 0x00, 0xff]),
        Buffer.from(FAKE.anthropicKey),
        Buffer.from([0x00, 0xfe]),
      ]),
    );

    const result = runCheck(bundleDir);

    expect(result.status).toBe(1);
    expect(result.stderr).toContain('Anthropic API 키');
  });

  test('검사할 디렉터리를 주지 않으면 사용법 오류로 실패한다', () => {
    const result = runCheck();

    expect(result.status).toBe(2);
  });

  test('번들 출력이 없거나 비어 있으면 통과로 처리하지 않는다', () => {
    expect(runCheck(path.join(bundleDir, 'missing')).status).toBe(2);
    expect(runCheck(bundleDir).status).toBe(2);
  });
});
