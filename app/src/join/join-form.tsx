import { useFocusEffect, useRouter } from 'expo-router';
import { useCallback, useRef, useState } from 'react';
import { Button, StyleSheet, Text, TextInput, View } from 'react-native';

import { joinTrip } from '@/api/endpoints';
import { errorGuidance } from '@/api/error-guidance';
import { ApiError } from '@/api/errors';
import type { Trip } from '@/api/types';
import { trimTripText } from '@/trips/create-trip-validation';

import { hasNicknameLength, NICKNAME_RULE, validateNickname } from './nickname';

// 서버의 INVITE_EXPIRED 응답과 같은 문구를 쓰도록 공용 안내 표에서 가져온다.
const INVITE_EXPIRED_GUIDANCE = errorGuidance(new ApiError('INVITE_EXPIRED', '', null));

export function ExpiredInvite() {
  const router = useRouter();
  return (
    <View style={styles.screen}>
      <Text accessibilityRole="alert" style={styles.title}>
        {INVITE_EXPIRED_GUIDANCE}
      </Text>
      <Button
        onPress={() => {
          // 다른 화면 위에 딥링크로 열렸으면 쌓인 화면을 정리해 처음 화면이 겹치지 않게 한다.
          if (router.canDismiss()) router.dismissAll();
          router.replace('/');
        }}
        title="처음 화면으로"
      />
    </View>
  );
}

/** S1 닉네임 입력. 초대 토큰으로 여행방에 참여한다(FR-014, US-03). */
export function JoinForm({
  token,
  onJoined,
}: {
  token: string;
  /** 새로 참여했거나(201) 이미 멤버여서(200) 여행방을 받으면 부른다. */
  onJoined: (trip: Trip) => void;
}) {
  const [nickname, setNickname] = useState('');
  const [nicknameError, setNicknameError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [expired, setExpired] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const submitLock = useRef(false);
  /** 화면을 떠날 때마다 1씩 올린다. 요청을 보낼 때의 값과 다르면 그 요청의 응답은 버린다. */
  const leaveCount = useRef(0);

  // 화면을 떠나면(뒤로 가기, 다른 초대 열기) 진행 중인 참여 요청의 응답을 버린다.
  // 늦게 온 응답이 지금 보이는 화면을 여행방으로 바꾸지 않게 하고, 돌아오면 다시 참여할 수 있게 한다.
  useFocusEffect(
    useCallback(
      () => () => {
        leaveCount.current += 1;
        submitLock.current = false;
        setSubmitting(false);
      },
      [],
    ),
  );

  async function submit() {
    if (submitLock.current) return;
    const input = { nickname: trimTripText(nickname) };
    const ruleError = validateNickname(input.nickname);
    setNicknameError(ruleError);
    setError(null);
    if (ruleError) return;

    submitLock.current = true;
    setSubmitting(true);
    const sentAt = leaveCount.current;
    let trip: Trip;
    try {
      trip = await joinTrip(token, input);
    } catch (error) {
      if (sentAt !== leaveCount.current) return;
      showError(error);
      submitLock.current = false;
      setSubmitting(false);
      return;
    }
    if (sentAt !== leaveCount.current) return;
    onJoined(trip);
  }

  function showError(error: unknown) {
    if (!(error instanceof ApiError)) {
      setError(errorGuidance(error));
    } else if (error.code === 'INVITE_EXPIRED') {
      // 만료·재발급·없는 토큰(TC-20). 같은 링크로는 참여할 수 없으므로 입력란을 닫는다.
      setExpired(true);
    } else if (error.code === 'NICKNAME_TAKEN') {
      setNicknameError(errorGuidance(error));
    } else if (error.code === 'INVALID_INPUT' && error.field === 'nickname') {
      // 서버 규칙과 앱 규칙이 어긋난 경우다. 길이가 규칙을 벗어났을 때만 길이 규칙을 보여 주고(TC-10),
      // 다른 이유면 입력값을 확인하도록 입력란에 안내한다.
      setNicknameError(
        hasNicknameLength(trimTripText(nickname)) ? errorGuidance(error) : NICKNAME_RULE,
      );
    } else {
      setError(errorGuidance(error));
    }
  }

  if (expired) return <ExpiredInvite />;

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
          onChangeText={(text) => {
            setNickname(text);
            setNicknameError(null);
          }}
          onSubmitEditing={submit}
          placeholder="2~12자"
          returnKeyType="done"
          style={[styles.input, nicknameError ? styles.inputInvalid : null]}
          value={nickname}
        />
        {nicknameError ? <Text style={styles.error}>{nicknameError}</Text> : null}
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
  inputInvalid: {
    borderColor: '#D70015',
  },
  error: {
    color: '#D70015',
  },
});
