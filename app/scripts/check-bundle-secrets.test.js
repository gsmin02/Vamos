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
  // 세분화된 개인 액세스 토큰(fine-grained PAT): 접두사, 22자, 밑줄, 59자.
  githubFineGrainedToken: join('github', '_pat_', 'E5'.repeat(11), '_', 'F6'.repeat(29), 'G'),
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
    ['GitHub 토큰', FAKE.githubFineGrainedToken],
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

  // Hermes는 비ASCII 문자가 든 문자열을 UTF-16LE로 저장한다. 문자열의 시작 위치는 짝수·홀수 바이트 모두 가능하다.
  test.each([
    ['짝수', 4],
    ['홀수', 5],
  ])(
    'Hermes 바이트코드의 UTF-16LE 문자열을 %s 오프셋에서도 찾고 파일 바이트 기준 위치를 알린다',
    (_, headerLength) => {
      writeCleanBundle();
      const prefix = '키: ';
      writeBundleFile(
        '_expo/static/js/android/entry-cdef.hbc',
        Buffer.concat([
          Buffer.alloc(headerLength, 0xc6),
          Buffer.from(prefix + FAKE.anthropicKey, 'utf16le'),
          Buffer.from([0x00, 0x00]),
        ]),
      );

      const result = runCheck(bundleDir);

      const offset = headerLength + prefix.length * 2;
      expect(result.status).toBe(1);
      expect(result.stderr).toContain(
        `${path.join('_expo', 'static', 'js', 'android', 'entry-cdef.hbc')}: Anthropic API 키 (오프셋 ${offset})`,
      );
      expect(result.stderr).toContain('1건');
      expect(result.stderr).not.toContain(FAKE.anthropicKey);
    },
  );

  // 프로젝트에 설치된 Hermes 컴파일러로 실제 바이트코드를 만들어 확인한다. 지원하지 않는 OS에서는 건너뛴다.
  const HERMESC = path.join(
    path.dirname(require.resolve('hermes-compiler')),
    'hermesc',
    { darwin: 'osx-bin', linux: 'linux64-bin' }[process.platform] ?? 'unsupported',
    'hermesc',
  );
  (fs.existsSync(HERMESC) ? test.each : test.skip.each)([
    ['ASCII', 'key: '],
    ['비ASCII(UTF-16LE)', '키: '],
  ])('hermesc로 컴파일한 %s 문자열의 키를 찾는다', (_, prefix) => {
    writeCleanBundle();
    const source = path.join(bundleDir, 'source.js');
    const output = path.join(bundleDir, '_expo', 'static', 'js', 'ios', 'entry-89ab.hbc');
    fs.writeFileSync(source, `globalThis.k = ${JSON.stringify(prefix + FAKE.anthropicKey)};\n`);
    try {
      const compile = spawnSync(HERMESC, ['-emit-binary', '-out', output, source]);
      expect(compile.status).toBe(0);
    } finally {
      fs.rmSync(source, { force: true });
    }

    const result = runCheck(bundleDir);

    expect(result.status).toBe(1);
    expect(result.stderr).toContain('Anthropic API 키');
    expect(result.stderr).not.toContain(FAKE.anthropicKey);
  });

  test.each([
    ['Kakao 인증 헤더 설명', 'Authorization: KakaoAK {REST_API_KEY}'],
    ['Kakao 헤더 조립 코드', 'headers.Authorization="KakaoAK "+key;'],
    ['GitHub 토큰 접두사 설명', 'Use a token that starts with github_pat_ here.'],
  ])('%s처럼 키 값이 없는 문자열은 통과한다', (_, text) => {
    writeCleanBundle();
    writeBundleFile('_expo/static/js/web/docs-89ab.js', `var d=${JSON.stringify(text)};`);

    const result = runCheck(bundleDir);

    expect(result.status).toBe(0);
  });

  describe('심볼릭 링크', () => {
    let outsideDir;

    beforeEach(() => {
      outsideDir = fs.mkdtempSync(path.join(os.tmpdir(), 'vamos-outside-'));
      fs.writeFileSync(
        path.join(outsideDir, 'leak.js'),
        `var k=${JSON.stringify(FAKE.anthropicKey)};`,
      );
    });

    afterEach(() => {
      fs.rmSync(outsideDir, { recursive: true, force: true });
    });

    test('하위 항목의 심볼릭 링크는 따라가지 않아 출력 밖의 파일과 순환을 검사하지 않는다', () => {
      writeCleanBundle();
      fs.symlinkSync(outsideDir, path.join(bundleDir, 'linked-dir'), 'dir');
      fs.symlinkSync(
        path.join(outsideDir, 'leak.js'),
        path.join(bundleDir, 'linked-file.js'),
        'file',
      );
      fs.symlinkSync(bundleDir, path.join(bundleDir, '_expo', 'loop'), 'dir');

      const result = runCheck(bundleDir);

      expect(result.status).toBe(0);
      expect(result.stdout).toContain('4개 파일');
    });

    test('검사할 디렉터리 자체가 심볼릭 링크이면 사용법 오류로 실패한다', () => {
      const linkedRoot = path.join(bundleDir, 'linked-root');
      fs.symlinkSync(outsideDir, linkedRoot, 'dir');

      expect(runCheck(linkedRoot).status).toBe(2);
    });
  });

  test('검사할 디렉터리를 주지 않으면 사용법 오류로 실패한다', () => {
    const result = runCheck();

    expect(result.status).toBe(2);
  });

  test('인자가 둘 이상이면 사용법 오류로 실패한다', () => {
    writeCleanBundle();

    expect(runCheck(bundleDir, 'extra').status).toBe(2);
  });

  test('번들 출력이 없거나 비어 있으면 통과로 처리하지 않는다', () => {
    expect(runCheck(path.join(bundleDir, 'missing')).status).toBe(2);
    expect(runCheck(bundleDir).status).toBe(2);
  });

  test('번들 파일 없이 metadata.json만 있으면 통과로 처리하지 않는다', () => {
    writeBundleFile('metadata.json', '{"version":0,"bundler":"metro"}');

    expect(runCheck(bundleDir).status).toBe(2);
  });
});
