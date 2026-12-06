#!/usr/bin/env node
// 앱 번들 출력(npx expo export)에 외부 API 키와 서버 비밀값이 들어가지 않았는지 검사한다(NFR-004).
// 사용법: node scripts/check-bundle-secrets.js <번들 출력 디렉터리>
// 종료 코드: 0 통과, 1 비밀값 발견, 2 사용법 오류 또는 검사할 번들 파일 없음.
const fs = require('fs');
const path = require('path');

const RULES = [
  { name: 'Anthropic API 키', pattern: /sk-ant-[A-Za-z0-9_-]{20,}/ },
  { name: 'Google API 키', pattern: /AIza[0-9A-Za-z_-]{35}/ },
  {
    // 기존 토큰(ghp_ 등)과 세분화된 개인 액세스 토큰(github_pat_<22자>_<59자>).
    name: 'GitHub 토큰',
    pattern: /gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9]{22}_[A-Za-z0-9]{59}/,
  },
  { name: 'AWS 액세스 키 ID', pattern: /(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Za-z0-9])/ },
  // REST API 키(16진수 32자)가 바로 이어질 때만 잡는다. 키 없는 설명 문구는 통과한다.
  { name: 'Kakao REST API 인증 헤더', pattern: /KakaoAK\s+[0-9a-fA-F]{32}(?![0-9A-Za-z])/ },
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

// 이 확장자의 파일이 하나도 없으면 번들 출력이 아니다.
const BUNDLE_EXTENSIONS = new Set(['.js', '.cjs', '.mjs', '.hbc']);

// 심볼릭 링크는 따라가지 않는다. 출력 밖의 경로와 링크 순환을 검사 대상에서 뺀다.
function listFiles(dir) {
  const files = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const entryPath = path.join(dir, entry.name);
    const stat = fs.lstatSync(entryPath);
    if (stat.isDirectory()) {
      files.push(...listFiles(entryPath));
    } else if (stat.isFile()) {
      files.push(entryPath);
    }
  }
  return files;
}

// 파일을 세 가지로 읽어 검사한다. 바이트 그대로(latin1)는 JS와 Hermes의 ASCII 문자열을,
// UTF-16LE는 Hermes가 비ASCII 문자가 든 문자열을 저장한 형식을 짝수·홀수 시작 위치에서 본다.
// 각 보기의 문자 위치를 파일 바이트 위치로 바꿔 돌려준다.
function* textViews(bytes) {
  yield { text: bytes.toString('latin1'), toOffset: (index) => index };
  for (const alignment of [0, 1]) {
    yield {
      text: bytes.subarray(alignment).toString('utf16le'),
      toOffset: (index) => index * 2 + alignment,
    };
  }
}

function findSecrets(bytes) {
  const found = new Map();
  for (const view of textViews(bytes)) {
    for (const rule of RULES) {
      const match = rule.pattern.exec(view.text);
      if (match) {
        const offset = view.toOffset(match.index);
        found.set(`${rule.name}@${offset}`, { rule: rule.name, offset });
      }
    }
  }
  return [...found.values()];
}

function main(args) {
  if (args.length !== 1) {
    console.error('사용법: node scripts/check-bundle-secrets.js <번들 출력 디렉터리>');
    return 2;
  }
  const [bundleDir] = args;
  // 검사할 디렉터리 자체도 심볼릭 링크가 아닌 실제 디렉터리여야 한다.
  if (!fs.existsSync(bundleDir) || !fs.lstatSync(bundleDir).isDirectory()) {
    console.error(`번들 출력 디렉터리가 없습니다: ${bundleDir}`);
    return 2;
  }

  const files = listFiles(bundleDir);
  if (!files.some((file) => BUNDLE_EXTENSIONS.has(path.extname(file)))) {
    console.error(`검사할 번들 파일(.js, .cjs, .mjs, .hbc)이 없습니다: ${bundleDir}`);
    return 2;
  }

  let findings = 0;
  for (const file of files) {
    for (const { rule, offset } of findSecrets(fs.readFileSync(file))) {
      // 발견한 값은 출력하지 않고 위치만 알린다.
      console.error(`${path.relative(bundleDir, file)}: ${rule} (오프셋 ${offset})`);
      findings += 1;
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
