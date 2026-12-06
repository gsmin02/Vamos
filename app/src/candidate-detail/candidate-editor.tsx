import { useState } from 'react';
import { Button, Pressable, Text, TextInput, View } from 'react-native';

import type { CandidatePatch, Category } from '@/api/types';
import { CATEGORIES, CATEGORY_LABELS } from '@/resolve/labels';
import { checkReason, REASON_MAX } from '@/resolve/text';

import { styles } from './styles';

type Props = {
  categories: Category[];
  reason: string | null;
  disabled: boolean;
  saving: boolean;
  onSave: (patch: CandidatePatch) => void;
};

export function CandidateEditor({ categories, reason, disabled, saving, onSave }: Props) {
  const [selected, setSelected] = useState(categories);
  const [reasonText, setReasonText] = useState(reason ?? '');
  const checkedReason = checkReason(reasonText);
  const validCategories = selected.length >= 1 && selected.length <= 3;
  const patch: CandidatePatch = {};

  if (
    selected.length !== categories.length ||
    selected.some((category, index) => category !== categories[index])
  ) {
    patch.categories = selected;
  }
  if ('reason' in checkedReason && checkedReason.reason !== reason) {
    patch.reason = checkedReason.reason;
  }

  const canSave =
    !disabled && validCategories && !('error' in checkedReason) && Object.keys(patch).length > 0;

  function toggle(category: Category) {
    setSelected((current) =>
      current.includes(category)
        ? current.filter((item) => item !== category)
        : [...current, category],
    );
  }

  return (
    <View style={styles.card}>
      <Text style={styles.heading}>범주(1~3개)</Text>
      <View style={styles.options}>
        {CATEGORIES.map((category) => {
          const checked = selected.includes(category);
          return (
            <Pressable
              key={category}
              accessibilityRole="checkbox"
              accessibilityState={{ checked, disabled }}
              disabled={disabled}
              onPress={() => toggle(category)}
              style={[styles.option, checked && styles.selected]}
            >
              <Text style={checked ? styles.selectedLabel : styles.text}>
                {CATEGORY_LABELS[category]}
              </Text>
            </Pressable>
          );
        })}
      </View>
      {!validCategories && <Text style={styles.error}>범주는 1~3개를 골라 주세요.</Text>}

      <Text style={styles.heading}>추천 이유(선택)</Text>
      <TextInput
        accessibilityLabel="추천 이유"
        style={styles.input}
        value={reasonText}
        onChangeText={setReasonText}
        editable={!disabled}
        multiline
      />
      <Text style={styles.counter}>
        {checkedReason.length}/{REASON_MAX}
      </Text>
      {'error' in checkedReason && <Text style={styles.error}>{checkedReason.error}</Text>}
      <Button
        title={saving ? '후보 정보 저장 중' : '후보 정보 저장'}
        disabled={!canSave}
        onPress={() => {
          if (canSave) onSave(patch);
        }}
      />
    </View>
  );
}
