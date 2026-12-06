import { Button, Pressable, Text, TextInput, View } from 'react-native';

import type { Choice, HardReason, MyVote, VoteRequest } from '@/api/types';
import { codePointLength } from '@/resolve/text';
import { trimTripText } from '@/trips/create-trip-validation';

import { styles } from './styles';
import { useDraft } from './use-draft';
import { CHOICE_LABELS, HARD_REASON_LABELS } from './vote-labels';

const CHOICES = Object.keys(CHOICE_LABELS) as Choice[];
const HARD_REASONS = Object.keys(HARD_REASON_LABELS) as HardReason[];
const MEMO_MAX = 100;
const MEMO_HINT = '건강 정보 등 민감한 내용은 적지 마세요';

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
    <View style={styles.card}>
      <Text accessibilityRole="header" style={styles.heading}>
        내 의사 표시
      </Text>
      {locked && (
        <Text accessibilityRole="alert" style={styles.text}>
          확정된 후보는 의사를 바꿀 수 없어요.
        </Text>
      )}
      <View style={styles.options}>
        {CHOICES.map((option) => {
          const checked = choice === option;
          return (
            <Pressable
              key={option}
              accessibilityRole="radio"
              accessibilityState={{ checked, disabled: readOnly }}
              disabled={readOnly}
              onPress={() => setChoice(option)}
              style={[styles.option, checked && styles.selected]}
            >
              <Text style={checked ? styles.selectedLabel : styles.text}>
                {CHOICE_LABELS[option]}
              </Text>
            </Pressable>
          );
        })}
      </View>
      {choice === 'HARD' && (
        <>
          <Text style={styles.heading}>어려워요 사유(필수)</Text>
          <View style={styles.options}>
            {HARD_REASONS.map((reason) => {
              const checked = hardReason === reason;
              return (
                <Pressable
                  key={reason}
                  accessibilityRole="radio"
                  accessibilityState={{ checked, disabled: readOnly }}
                  disabled={readOnly}
                  onPress={() => setHardReason(reason)}
                  style={[styles.option, checked && styles.selected]}
                >
                  <Text style={checked ? styles.selectedLabel : styles.text}>
                    {HARD_REASON_LABELS[reason]}
                  </Text>
                </Pressable>
              );
            })}
          </View>
          {missingReason && !locked && (
            <Text accessibilityRole="alert" style={styles.error}>
              어려워요를 고르면 사유를 선택해야 해요.
            </Text>
          )}
          <Text style={styles.heading}>메모(선택)</Text>
          <Text style={styles.text}>{MEMO_HINT}</Text>
          <TextInput
            accessibilityLabel="어려워요 메모"
            accessibilityHint={MEMO_HINT}
            style={styles.input}
            value={memoText}
            onChangeText={setMemoText}
            editable={!readOnly}
            multiline
          />
          <Text style={styles.counter}>
            {memoLength}/{MEMO_MAX}
          </Text>
          {memoLength > MEMO_MAX && (
            <Text style={styles.error}>메모는 {MEMO_MAX}자 이하로 입력해 주세요.</Text>
          )}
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
    </View>
  );
}
