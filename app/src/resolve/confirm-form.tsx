import { useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';

import type { Category } from '@/api/types';
import { spacing } from '@/theme/tokens';
import { Button } from '@/ui/button';
import { Card } from '@/ui/card';
import { Chip } from '@/ui/chip';
import { Notice } from '@/ui/notice';
import { layoutStyles, textStyles } from '@/ui/styles';
import { TextField } from '@/ui/text-field';

import { CATEGORIES, CATEGORY_LABELS } from './labels';
import { REASON_MAX, checkReason } from './text';

const CATEGORY_MAX = 3;

/** 범주 기본값은 고른 장소의 추천 범주다(api.md 7.15). 중복을 빼고 앞에서 3개까지 쓴다. */
function defaultCategories(hint: Category[]): Category[] {
  const unique = [...new Set(hint)].slice(0, CATEGORY_MAX);
  return unique.length > 0 ? unique : ['ETC'];
}

type ConfirmFormProps = {
  categoryHint: Category[];
  disabled: boolean;
  saving: boolean;
  error: string | null;
  onSubmit: (categories: Category[], reason: string | null) => void;
};

/** 고른 장소의 범주(1~3개)와 추천 이유(0~200자)를 정해 저장한다. 장소를 바꾸면 key로 새로 만든다. */
export function ConfirmForm({ categoryHint, disabled, saving, error, onSubmit }: ConfirmFormProps) {
  const [categories, setCategories] = useState(() => defaultCategories(categoryHint));
  const [reasonText, setReasonText] = useState('');

  const reason = checkReason(reasonText);
  const categoryError = categories.length === 0 ? '범주는 1~3개를 골라 주세요.' : null;
  const canSave = !disabled && categoryError === null && !('error' in reason);

  function toggle(category: Category) {
    // 고른 순서를 지킨다. 첫 범주가 확정 목록의 묶음이 된다(D17).
    // 칩 잠금은 다시 그린 뒤에 걸리므로 한 프레임 안의 연타도 여기서 3개까지만 받는다.
    setCategories((current) =>
      current.includes(category)
        ? current.filter((item) => item !== category)
        : current.length >= CATEGORY_MAX
          ? current
          : [...current, category],
    );
  }

  return (
    <Card style={styles.card}>
      <View style={styles.group}>
        <Text style={textStyles.label}>범주(1~3개)</Text>
        <View style={layoutStyles.chips}>
          {CATEGORIES.map((category) => {
            const checked = categories.includes(category);
            const chipDisabled = disabled || (!checked && categories.length >= CATEGORY_MAX);
            return (
              <Chip
                key={category}
                label={CATEGORY_LABELS[category]}
                selected={checked}
                disabled={chipDisabled}
                accessibilityRole="checkbox"
                accessibilityLabel={CATEGORY_LABELS[category]}
                accessibilityState={{ checked, disabled: chipDisabled }}
                onPress={() => toggle(category)}
              />
            );
          })}
        </View>
        {categoryError ? <Text style={textStyles.fieldError}>{categoryError}</Text> : null}
      </View>

      <View style={styles.group}>
        <Text style={textStyles.label}>추천 이유(선택)</Text>
        <TextField
          accessibilityLabel="추천 이유"
          value={reasonText}
          onChangeText={setReasonText}
          editable={!disabled}
          invalid={'error' in reason}
          multiline
        />
        <Text style={styles.counter}>
          {reason.length}/{REASON_MAX}
        </Text>
        {'error' in reason ? <Text style={textStyles.fieldError}>{reason.error}</Text> : null}
      </View>

      {error ? <Notice accessibilityRole="alert">{error}</Notice> : null}
      <Button
        title={saving ? '저장하는 중' : '이 장소로 저장'}
        disabled={!canSave}
        onPress={() => {
          if (canSave && !('error' in reason)) onSubmit(categories, reason.reason);
        }}
      />
    </Card>
  );
}

const styles = StyleSheet.create({
  card: { gap: spacing.lg },
  group: { gap: spacing.sm },
  counter: { ...textStyles.caption, alignSelf: 'flex-end' },
});
