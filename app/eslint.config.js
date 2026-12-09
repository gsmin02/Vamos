// https://docs.expo.dev/guides/using-eslint/
const { defineConfig } = require('eslint/config');
const expoConfig = require('eslint-config-expo/flat');
const prettierConfig = require('eslint-config-prettier/flat');

module.exports = defineConfig([
  expoConfig,
  prettierConfig,
  {
    ignores: ['dist/*', '.expo/*'],
  },
  {
    // 누르는 요소는 누름 반응이 있는 공용 Touchable로 그린다(D55). Pressable은 그 컴포넌트 안에서만 쓴다.
    files: ['src/**/*.{ts,tsx}'],
    ignores: ['src/ui/touchable.tsx'],
    rules: {
      'no-restricted-imports': [
        'error',
        {
          paths: [
            {
              name: 'react-native',
              importNames: ['Pressable'],
              message: '누름 반응이 있는 @/ui/touchable의 Touchable을 쓴다.',
            },
          ],
        },
      ],
    },
  },
]);
