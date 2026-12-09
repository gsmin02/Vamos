import type { ComponentProps } from 'react';
import { Text, View } from 'react-native';

import type { Choice, HardReason, MyVote, VoteRequest } from '@/api/types';
import { codePointLength } from '@/resolve/text';
import { trimTripText } from '@/trips/create-trip-validation';
import { Button } from '@/ui/button';
import { Card } from '@/ui/card';
import { Chip } from '@/ui/chip';
import { Notice } from '@/ui/notice';
import { layoutStyles, textStyles } from '@/ui/styles';
import { TextField } from '@/ui/text-field';

import { styles } from './styles';
import { useDraft } from './use-draft';
import { CHOICE_LABELS, HARD_REASON_LABELS } from './vote-labels';

const CHOICES = Object.keys(CHOICE_LABELS) as Choice[];
const HARD_REASONS = Object.keys(HARD_REASON_LABELS) as HardReason[];
const MEMO_MAX = 100;
const MEMO_HINT = '건강 정보 등 민감한 내용은 적지 마세요';

/** 고른 의사 표시의 칩 색. 후보 목록과 결과의 막대 색과 같다. */
const CHOICE_TONES: Record<Choice, ComponentProps<typeof Chip>['tone']> = {
  WANT: 'primary',
  NEUTRAL: 'neutral',
  HARD: 'accent',
};

type Props = {
  myVote: MyVote | null;
  disabled: boolean;
  locked: boolean;
  saving: boolean;
  onSave: (vote: VoteRequest) => void;
};

export function VoteForm({ myVote, disabled, locked, saving, onSave }: Props) {
  const [choice, setChoice] = useDraft(myVote?.choice ?? null);
  const [hardReason, setHardReason] = useDraft(myVote?.hard_reason ?? null);
  const [memoText, setMemoText] = useDraft(myVote?.memo ?? '');
  const memo = trimTripText(memoText);
  const memoLength = codePointLength(memo);
  const readOnly = disabled || locked;
  const missingReason = choice === 'HARD' && hardReason === null;
  // 지금 저장된 의사와 같으면 다시 보낼 필요가 없다.
  const unchanged =
    choice === myVote?.choice &&
    (choice !== 'HARD' || (hardReason === myVote.hard_reason && (memo || null) === myVote.memo));
  const canSave =
    !readOnly &&
    choice !== null &&
    !unchanged &&
    (choice !== 'HARD' || (hardReason !== null && memoLength <= MEMO_MAX));

  return (
    <Card style={styles.card}>
      <View style={styles.group}>
        <Text accessibilityRole="header" style={textStyles.heading}>
          내 의사 표시
        </Text>
        {locked && (
          <Notice tone="info" accessibilityRole="alert">
            확정된 후보는 의사를 바꿀 수 없어요.
          </Notice>
        )}
        <View style={layoutStyles.chips}>
          {CHOICES.map((option) => {
            const checked = choice === option;
            return (
              <Chip
                key={option}
                label={CHOICE_LABELS[option]}
                selected={checked}
                disabled={readOnly}
                tone={CHOICE_TONES[option]}
                accessibilityRole="radio"
                accessibilityState={{ checked, disabled: readOnly }}
                onPress={() => setChoice(option)}
              />
            );
          })}
        </View>
      </View>
      {choice === 'HARD' && (
        <>
          <View style={styles.group}>
            <Text style={textStyles.label}>어려워요 사유(필수)</Text>
            <View style={layoutStyles.chips}>
              {HARD_REASONS.map((reason) => {
                const checked = hardReason === reason;
                return (
                  <Chip
                    key={reason}
                    label={HARD_REASON_LABELS[reason]}
                    selected={checked}
                    disabled={readOnly}
                    tone="accent"
                    accessibilityRole="radio"
                    accessibilityState={{ checked, disabled: readOnly }}
                    onPress={() => setHardReason(reason)}
                  />
                );
              })}
            </View>
            {missingReason && !locked && (
              <Text accessibilityRole="alert" style={textStyles.fieldError}>
                어려워요를 고르면 사유를 선택해야 해요.
              </Text>
            )}
          </View>
          <View style={styles.group}>
            <Text style={textStyles.label}>메모(선택)</Text>
            <Text style={textStyles.caption}>{MEMO_HINT}</Text>
            <TextField
              accessibilityLabel="어려워요 메모"
              accessibilityHint={MEMO_HINT}
              value={memoText}
              onChangeText={setMemoText}
              editable={!readOnly}
              invalid={memoLength > MEMO_MAX}
              multiline
            />
            <Text style={styles.counter}>
              {memoLength}/{MEMO_MAX}
            </Text>
            {memoLength > MEMO_MAX && (
              <Text style={textStyles.fieldError}>메모는 {MEMO_MAX}자 이하로 입력해 주세요.</Text>
            )}
          </View>
        </>
      )}
      <Button
        title={saving ? '의사 표시 저장 중' : '의사 표시 저장'}
        disabled={!canSave}
        onPress={() => {
          if (!canSave) return;
          onSave(
            choice === 'HARD'
              ? { choice, hard_reason: hardReason, memo: memo || null }
              : { choice },
          );
        }}
      />
    </Card>
  );
}
