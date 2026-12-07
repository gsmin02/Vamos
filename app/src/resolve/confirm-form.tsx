import { useState } from 'react';
import { Button, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import type { Category } from '@/api/types';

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
    <View style={styles.card}>
      <Text style={styles.label}>범주(1~3개)</Text>
      <View style={styles.chips}>
        {CATEGORIES.map((category) => {
          const checked = categories.includes(category);
          const chipDisabled = disabled || (!checked && categories.length >= CATEGORY_MAX);
          return (
            <Pressable
              key={category}
              accessibilityRole="checkbox"
              accessibilityLabel={CATEGORY_LABELS[category]}
              accessibilityState={{ checked, disabled: chipDisabled }}
              disabled={chipDisabled}
              onPress={() => toggle(category)}
              style={[
                styles.chip,
                checked && styles.chipChecked,
                chipDisabled && styles.chipDisabled,
              ]}
            >
              <Text style={[styles.chipLabel, checked && styles.chipLabelChecked]}>
                {CATEGORY_LABELS[category]}
              </Text>
            </Pressable>
          );
        })}
      </View>
      {categoryError ? <Text style={styles.error}>{categoryError}</Text> : null}

      <Text style={styles.label}>추천 이유(선택)</Text>
      <TextInput
        accessibilityLabel="추천 이유"
        value={reasonText}
        onChangeText={setReasonText}
        editable={!disabled}
        multiline
        style={styles.input}
      />
      <Text style={styles.counter}>
        {reason.length}/{REASON_MAX}
      </Text>
      {'error' in reason ? <Text style={styles.error}>{reason.error}</Text> : null}

      {error ? (
        <Text style={styles.error} accessibilityRole="alert">
          {error}
        </Text>
      ) : null}
      <Button
        title={saving ? '저장하는 중' : '이 장소로 저장'}
        disabled={!canSave}
        onPress={() => {
          if (canSave && !('error' in reason)) onSubmit(categories, reason.reason);
        }}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    gap: 8,
    padding: 16,
    borderWidth: 1,
    borderColor: '#dce4ee',
    borderRadius: 12,
    backgroundColor: '#fff',
  },
  label: { fontSize: 15, fontWeight: '600', color: '#182a40' },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: {
    minHeight: 44,
    justifyContent: 'center',
    paddingHorizontal: 12,
    borderWidth: 1,
    borderColor: '#b8c6d6',
    borderRadius: 22,
  },
  chipChecked: { backgroundColor: '#1456ad', borderColor: '#1456ad' },
  chipDisabled: { opacity: 0.5 },
  chipLabel: { fontSize: 14, color: '#182a40' },
  chipLabelChecked: { color: '#fff', fontWeight: '600' },
  input: {
    minHeight: 80,
    borderWidth: 1,
    borderColor: '#b8c6d6',
    borderRadius: 8,
    padding: 10,
    fontSize: 16,
    color: '#182a40',
    textAlignVertical: 'top',
  },
  counter: { alignSelf: 'flex-end', fontSize: 13, color: '#52647a' },
  error: { fontSize: 14, color: '#b3261e' },
});
