import * as Clipboard from 'expo-clipboard';
import { useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Button, ScrollView, Share, StyleSheet, Text, View } from 'react-native';

import { getTrip, reissueInvite } from '@/api/endpoints';
import { errorGuidance } from '@/api/error-guidance';
import type { Role } from '@/api/types';

import { loadRecentInvite, saveRecentInvite, type RecentInvite } from './recent-invite';

type InviteState =
  | { name: string; role: Role; invite: RecentInvite | null; storageError: boolean }
  | { error: string }
  | null;

function isActive(invite: RecentInvite | null): invite is RecentInvite {
  return invite !== null && !!invite.url && Date.parse(invite.expires_at) > Date.now();
}

export function TripInvite({ tripId }: { tripId: string }) {
  const [state, setState] = useState<InviteState>(null);
  const [attempt, setAttempt] = useState(0);
  const [reissuing, setReissuing] = useState(false);
  const [feedback, setFeedback] = useState<{ message: string; isError: boolean } | null>(null);
  const reissueLock = useRef(false);

  useEffect(() => {
    let active = true;
    getTrip(tripId)
      .then(async (trip) => {
        if (!active) return;
        const stored =
          trip.my_role === 'HOST'
            ? await loadRecentInvite(tripId)
            : { invite: null, storageError: false };
        if (active) setState({ name: trip.name, role: trip.my_role, ...stored });
      })
      .catch((error: unknown) => {
        if (active) setState({ error: errorGuidance(error) });
      });
    return () => {
      active = false;
    };
  }, [tripId, attempt]);

  if (state === null) {
    return <ActivityIndicator accessibilityLabel="초대 정보 불러오는 중" style={styles.loading} />;
  }
  if ('error' in state) {
    return (
      <View style={styles.content}>
        <Text style={styles.error} accessibilityRole="alert">
          {state.error}
        </Text>
        <Button
          title="다시 시도"
          onPress={() => {
            setState(null);
            setAttempt(attempt + 1);
          }}
        />
      </View>
    );
  }

  const { name, role, invite, storageError } = state;

  async function issueNewLink() {
    if (role !== 'HOST' || reissueLock.current) return;
    reissueLock.current = true;
    setReissuing(true);
    setFeedback(null);
    try {
      const replacement = await reissueInvite(tripId);
      const saved = await saveRecentInvite(tripId, replacement);
      setState({
        name,
        role,
        invite: { url: replacement.url, expires_at: replacement.expires_at },
        storageError: !saved,
      });
      setFeedback({ message: '새 초대 링크를 발급했어요.', isError: false });
    } catch (error) {
      setFeedback({ message: errorGuidance(error), isError: true });
    } finally {
      reissueLock.current = false;
      setReissuing(false);
    }
  }

  async function sendInviteLink(action: 'copy' | 'share') {
    if (reissueLock.current) return;
    if (!isActive(invite)) {
      setFeedback({ message: '초대 링크가 만료됐어요.', isError: true });
      return;
    }
    setFeedback(null);
    try {
      if (action === 'copy') {
        const copied = await Clipboard.setStringAsync(invite.url, {
          android: { isSensitive: true },
        });
        setFeedback(
          copied
            ? { message: '초대 링크를 복사했어요.', isError: false }
            : { message: '초대 링크를 복사하지 못했어요.', isError: true },
        );
      } else {
        await Share.share({ message: invite.url });
      }
    } catch {
      setFeedback({
        message:
          action === 'copy' ? '초대 링크를 복사하지 못했어요.' : '공유 시트를 열지 못했어요.',
        isError: true,
      });
    }
  }

  const activeInvite = isActive(invite) ? invite : null;

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <Text style={styles.title} accessibilityRole="header">
        {name}
      </Text>
      {role === 'HOST' ? (
        <>
          {activeInvite ? (
            <View style={styles.card}>
              <Text style={styles.text} selectable>
                {activeInvite.url}
              </Text>
              <Button
                title="링크 복사"
                disabled={reissuing}
                onPress={() => sendInviteLink('copy')}
              />
              <Button
                title="공유하기"
                disabled={reissuing}
                onPress={() => sendInviteLink('share')}
              />
            </View>
          ) : (
            <Text style={styles.text}>
              {invite ? '초대 링크가 만료됐어요.' : '기기에 저장된 초대 링크가 없어요.'}
            </Text>
          )}
          <View style={styles.card}>
            <Text style={styles.text}>새 링크를 발급하면 이전 링크는 사용할 수 없어요.</Text>
            <Button
              title={reissuing ? '발급하는 중' : '초대 링크 재발급'}
              disabled={reissuing}
              onPress={issueNewLink}
            />
          </View>
          {storageError ? (
            <Text accessibilityRole="alert" style={styles.error}>
              기기 보안 저장소에 접근하지 못했어요.
            </Text>
          ) : null}
          {feedback ? (
            <Text
              accessibilityRole={feedback.isError ? 'alert' : undefined}
              accessibilityLiveRegion="polite"
              style={feedback.isError ? styles.error : styles.text}
            >
              {feedback.message}
            </Text>
          ) : null}
        </>
      ) : (
        <Text style={styles.text}>방장에게 초대 링크를 요청해 주세요.</Text>
      )}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: '#f3f6fa' },
  content: { gap: 16, padding: 20 },
  loading: { flex: 1 },
  title: { color: '#182a40', fontSize: 22, fontWeight: '700' },
  text: { color: '#475b72', fontSize: 15 },
  card: {
    gap: 8,
    padding: 16,
    borderWidth: 1,
    borderColor: '#dce4ee',
    borderRadius: 12,
    backgroundColor: '#fff',
  },
  error: { color: '#9d241f' },
});
