import { useState } from 'react';
import { Button, Pressable, Text, View } from 'react-native';

import type { Choice, MyVote, VoteRequest } from '@/api/types';

import { styles } from './styles';
import { CHOICE_LABELS } from './vote-labels';

const CHOICES = Object.keys(CHOICE_LABELS) as Choice[];

type Props = {
  myVote: MyVote | null;
  disabled: boolean;
  saving: boolean;
  onSave: (vote: VoteRequest) => void;
};

export function VoteForm({ myVote, disabled, saving, onSave }: Props) {
  const [choice, setChoice] = useState(myVote?.choice ?? null);
  const canSave = !disabled && choice !== null && choice !== 'HARD';

  return (
    <View style={styles.card}>
      <Text accessibilityRole="header" style={styles.heading}>
        내 의사 표시
      </Text>
      <View style={styles.options}>
        {CHOICES.map((option) => {
          const checked = choice === option;
          return (
            <Pressable
              key={option}
              accessibilityRole="radio"
              accessibilityState={{ checked, disabled }}
              disabled={disabled}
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
      <Button
        title={saving ? '의사 표시 저장 중' : '의사 표시 저장'}
        disabled={!canSave}
        onPress={() => {
          if (canSave) onSave({ choice });
        }}
      />
    </View>
  );
}
