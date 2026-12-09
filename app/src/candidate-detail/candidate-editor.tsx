import { Text, View } from 'react-native';

import type { CandidatePatch, Category } from '@/api/types';
import { CATEGORIES, CATEGORY_LABELS } from '@/resolve/labels';
import { checkReason, REASON_MAX } from '@/resolve/text';
import { Button } from '@/ui/button';
import { Card } from '@/ui/card';
import { Chip } from '@/ui/chip';
import { layoutStyles, textStyles } from '@/ui/styles';
import { TextField } from '@/ui/text-field';

import { styles } from './styles';
import { useDraft } from './use-draft';

type Props = {
  categories: Category[];
  reason: string | null;
  disabled: boolean;
  saving: boolean;
  onSave: (patch: CandidatePatch) => void;
};

function sameCategories(a: Category[], b: Category[]) {
  return a.length === b.length && a.every((category, index) => category === b[index]);
}

export function CandidateEditor({ categories, reason, disabled, saving, onSave }: Props) {
  const [selected, setSelected] = useDraft(categories, sameCategories);
  const [reasonText, setReasonText] = useDraft(reason ?? '');
  const checkedReason = checkReason(reasonText);
  const validCategories = selected.length >= 1 && selected.length <= 3;
  const patch: CandidatePatch = {};

  if (!sameCategories(selected, categories)) {
    patch.categories = selected;
  }
  if ('reason' in checkedReason && checkedReason.reason !== reason) {
    patch.reason = checkedReason.reason;
  }

  const canSave =
    !disabled && validCategories && !('error' in checkedReason) && Object.keys(patch).length > 0;

  // 원래 있던 범주는 원래 순서 자리로 되돌리고 새로 고른 범주는 그 뒤에 붙인다.
  // 첫 범주가 대표 범주(D17)라서, 껐다 켜기만으로 순서가 바뀌면 안 된다.
  function toggle(category: Category) {
    setSelected((current) => {
      if (current.includes(category)) return current.filter((item) => item !== category);
      const next = [...current, category];
      return [
        ...categories.filter((item) => next.includes(item)),
        ...next.filter((item) => !categories.includes(item)),
      ];
    });
  }

  return (
    <Card style={styles.card}>
      <View style={styles.group}>
        <Text style={textStyles.label}>범주(1~3개)</Text>
        <View style={layoutStyles.chips}>
          {CATEGORIES.map((category) => {
            const checked = selected.includes(category);
            return (
              <Chip
                key={category}
                label={CATEGORY_LABELS[category]}
                selected={checked}
                disabled={disabled}
                accessibilityRole="checkbox"
                accessibilityState={{ checked, disabled }}
                onPress={() => toggle(category)}
              />
            );
          })}
        </View>
        {selected.length > 0 && (
          <Text style={textStyles.caption}>대표 범주: {CATEGORY_LABELS[selected[0]]}</Text>
        )}
        {!validCategories && <Text style={textStyles.fieldError}>범주는 1~3개를 골라 주세요.</Text>}
      </View>

      <View style={styles.group}>
        <Text style={textStyles.label}>추천 이유(선택)</Text>
        <TextField
          accessibilityLabel="추천 이유"
          value={reasonText}
          onChangeText={setReasonText}
          editable={!disabled}
          invalid={'error' in checkedReason}
          multiline
        />
        <Text style={styles.counter}>
          {checkedReason.length}/{REASON_MAX}
        </Text>
        {'error' in checkedReason && (
          <Text style={textStyles.fieldError}>{checkedReason.error}</Text>
        )}
      </View>
      {/* 이 화면의 주요 행동은 의사 표시 저장이다. 후보 정보 저장은 보조 버튼으로 둔다. */}
      <Button
        title={saving ? '후보 정보 저장 중' : '후보 정보 저장'}
        variant="secondary"
        disabled={!canSave}
        onPress={() => {
          if (canSave) onSave(patch);
        }}
      />
    </Card>
  );
}
