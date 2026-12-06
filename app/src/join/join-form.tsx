import { useRef, useState } from 'react';
import { Button, StyleSheet, Text, TextInput, View } from 'react-native';

import { joinTrip } from '@/api/endpoints';
import { errorGuidance } from '@/api/error-guidance';

/** S1 닉네임 입력. 초대 토큰으로 여행방에 참여한다(FR-014, US-03). */
export function JoinForm({ token }: { token: string }) {
  const [nickname, setNickname] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const submitLock = useRef(false);

  async function submit() {
    if (submitLock.current) return;
    setError(null);
    submitLock.current = true;
    setSubmitting(true);
    try {
      await joinTrip(token, { nickname: nickname.trim() });
    } catch (error) {
      setError(errorGuidance(error));
      submitLock.current = false;
      setSubmitting(false);
    }
  }

  return (
    <View style={styles.screen}>
      <Text style={styles.title}>여행방에 참여해요</Text>
      <Text style={styles.description}>일행에게 보일 닉네임만 입력하면 바로 참여할 수 있어요.</Text>
      <View style={styles.field}>
        <Text style={styles.label}>닉네임</Text>
        <TextInput
          accessibilityLabel="닉네임"
          autoFocus
          editable={!submitting}
          onChangeText={setNickname}
          onSubmitEditing={submit}
          placeholder="2~12자"
          returnKeyType="done"
          style={styles.input}
          value={nickname}
        />
      </View>
      {error ? (
        <Text accessibilityRole="alert" style={styles.error}>
          {error}
        </Text>
      ) : null}
      <Button disabled={submitting} onPress={submit} title="참여하기" />
    </View>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
    gap: 16,
    padding: 24,
  },
  title: {
    fontSize: 24,
    fontWeight: '700',
  },
  description: {
    fontSize: 15,
  },
  field: {
    gap: 6,
  },
  label: {
    fontSize: 15,
    fontWeight: '600',
  },
  input: {
    borderColor: '#C7C7CC',
    borderRadius: 8,
    borderWidth: 1,
    fontSize: 16,
    paddingHorizontal: 12,
    paddingVertical: 10,
  },
  error: {
    color: '#D70015',
  },
});
