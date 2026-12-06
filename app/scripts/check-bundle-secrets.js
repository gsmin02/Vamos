#!/usr/bin/env node
// 앱 번들 출력(npx expo export)에 외부 API 키와 서버 비밀값이 들어가지 않았는지 검사한다(NFR-004).
// 사용법: node scripts/check-bundle-secrets.js <번들 출력 디렉터리>
// 종료 코드: 0 통과, 1 비밀값 발견, 2 사용법 오류 또는 검사할 파일 없음.
const fs = require('fs');
const path = require('path');

// Hermes 바이트코드(.hbc)와 에셋도 같이 읽도록 모든 파일을 바이트 그대로(latin1) 문자열로 바꿔 검사한다.
const RULES = [
  { name: 'Anthropic API 키', pattern: /sk-ant-[A-Za-z0-9_-]{20,}/ },
  { name: 'Google API 키', pattern: /AIza[0-9A-Za-z_-]{35}/ },
  { name: 'GitHub 토큰', pattern: /gh[pousr]_[A-Za-z0-9]{36,}/ },
  { name: 'AWS 액세스 키 ID', pattern: /(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Za-z0-9])/ },
  { name: 'Kakao REST API 인증 헤더', pattern: /KakaoAK\s/ },
  { name: '개인 키', pattern: /-----BEGIN[A-Z ]*PRIVATE KEY-----/ },
  {
    name: '자격 증명이 든 DB 주소',
    pattern:
      /(?:postgres(?:ql)?|mysql|mariadb|mongodb(?:\+srv)?|redis)(?:\+[a-z0-9]+)?:\/\/[^\s:@/'"`]+:[^\s@/'"`]+@/,
  },
  {
    // server/.env.example의 비밀 설정 이름. 앱이 서버 비밀값을 참조하려는 흔적이다.
    name: '서버 비밀 환경 변수명',
    pattern:
      /\b(?:ANTHROPIC_API_KEY|KAKAO_REST_API_KEY|CLOVA_OCR_SECRET|DATABASE_URL|GOOGLE_APPLICATION_CREDENTIALS)\b/,
  },
];

function listFiles(dir) {
  return fs
    .readdirSync(dir, { recursive: true, withFileTypes: true })
    .filter((entry) => entry.isFile())
    .map((entry) => path.join(entry.parentPath, entry.name));
}

function main(args) {
  const [bundleDir] = args;
  if (!bundleDir) {
    console.error('사용법: node scripts/check-bundle-secrets.js <번들 출력 디렉터리>');
    return 2;
  }
  if (!fs.existsSync(bundleDir) || !fs.statSync(bundleDir).isDirectory()) {
    console.error(`번들 출력 디렉터리가 없습니다: ${bundleDir}`);
    return 2;
  }

  const files = listFiles(bundleDir);
  if (files.length === 0) {
    console.error(`검사할 파일이 없습니다: ${bundleDir}`);
    return 2;
  }

  let findings = 0;
  for (const file of files) {
    const text = fs.readFileSync(file).toString('latin1');
    for (const rule of RULES) {
      const match = rule.pattern.exec(text);
      if (match) {
        // 발견한 값은 출력하지 않고 위치만 알린다.
        console.error(`${path.relative(bundleDir, file)}: ${rule.name} (오프셋 ${match.index})`);
        findings += 1;
      }
    }
  }

  if (findings > 0) {
    console.error(`앱 번들에서 비밀 정보 형식 ${findings}건을 찾았습니다.`);
    return 1;
  }
  console.log(`앱 번들 ${files.length}개 파일에서 비밀 정보 형식을 찾지 못했습니다.`);
  return 0;
}

process.exitCode = main(process.argv.slice(2));
