// https://docs.expo.dev/guides/customizing-metro/
const { getDefaultConfig } = require('expo/metro-config');

const config = getDefaultConfig(__dirname);

// 글꼴 라이선스 전문(assets/fonts/LICENSE-Pretendard.txt)을 글꼴과 함께 자산으로 싣는다(D56).
config.resolver.assetExts.push('txt');

module.exports = config;
