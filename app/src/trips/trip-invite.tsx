import * as Clipboard from 'expo-clipboard';
import { useCanGoBack, useRouter } from 'expo-router';
import { useEffect, useState } from 'react';
import { ActivityIndicator, ScrollView, Share, StyleSheet, Text, View } from 'react-native';

import { getTrip } from '@/api/endpoints';
import { errorGuidance } from '@/api/error-guidance';
import { ApiError } from '@/api/errors';
import type { Role } from '@/api/types';
import { colors, radius, spacing, typography } from '@/theme/tokens';
import { Button } from '@/ui/button';
import { Card } from '@/ui/card';
import { Notice } from '@/ui/notice';
import { layoutStyles, textStyles } from '@/ui/styles';

import {
  forgetRecentInvite,
  loadRecentInvite,
  useRecentInviteReissue,
  type RecentInvite,
} from './recent-invite';

type InviteState =
  | { name: string; role: Role; invite: RecentInvite | null; storageError: boolean }
  | { error: string; code: string | null }
  | null;

// 여행방이 없거나 멤버가 아니다. 다시 조회해도 같다(api.md 3장).
const FINAL_ERRORS: readonly string[] = ['NOT_FOUND', 'NOT_A_MEMBER'];

function isActive(invite: RecentInvite | null): invite is RecentInvite {
  return invite !== null && !!invite.url && Date.parse(invite.expires_at) > Date.now();
}

/** 화면에 보일 링크. 화면 캡처로 새지 않도록 토큰(마지막 경로)은 앞 4자만 남기고 가린다. 복사·공유는 전체 링크를 쓴다. */
function maskedUrl(url: string): string {
  return url.replace(/([^/]{0,4})[^/]*$/, '$1••••');
}

/** 만료 예정 시각을 기기 시간대의 YYYY-MM-DD HH:MM으로 안내한다. */
function expiryText(expiresAt: string): string {
  const date = new Date(expiresAt);
  const pad = (value: number) => String(value).padStart(2, '0');
  const day = `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
  return `${day} ${pad(date.getHours())}:${pad(date.getMinutes())}까지 쓸 수 있어요.`;
}

/** 다시 조회해도 같은 오류(없는 여행방, 멤버 아님)를 안내하고 이전 화면이나 여행방 목록으로 나가게 한다(api.md 3장). */
export function TripUnavailable({ message }: { message: string }) {
  const router = useRouter();
  const canGoBack = useCanGoBack();
  return (
    <View style={[layoutStyles.screen, layoutStyles.content]}>
      <Notice accessibilityRole="alert">{message}</Notice>
      {canGoBack ? <Button title="이전 화면으로" onPress={() => router.back()} /> : null}
      <Button
        title="여행방 목록으로"
        variant={canGoBack ? 'secondary' : 'primary'}
        onPress={() => {
          if (router.canDismiss()) router.dismissAll();
          router.replace('/');
        }}
      />
    </View>
  );
}

export function TripInvite({ tripId }: { tripId: string }) {
  const [state, setState] = useState<InviteState>(null);
  const [attempt, setAttempt] = useState(0);
  const { snapshot, getSnapshot, reissue } = useRecentInviteReissue(tripId);
  const [linkFeedback, setLinkFeedback] = useState<{
    snapshot: typeof snapshot;
    message: string;
    isError: boolean;
  } | null>(null);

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
        // 다시 등록해 신원이 바뀐 기기처럼 이 여행방에 들어갈 수 없으면 이전 신원의 링크를 남기지 않는다(D30).
        const code = error instanceof ApiError ? error.code : null;
        if (code !== null && FINAL_ERRORS.includes(code)) {
          void forgetRecentInvite(tripId);
        }
        if (active) setState({ error: errorGuidance(error), code });
      });
    return () => {
      active = false;
    };
  }, [tripId, attempt]);

  if (state === null) {
    return (
      <ActivityIndicator
        accessibilityLabel="초대 정보 불러오는 중"
        color={colors.primary}
        style={layoutStyles.loading}
      />
    );
  }
  if ('error' in state) {
    if (state.code !== null && FINAL_ERRORS.includes(state.code)) {
      return <TripUnavailable message={state.error} />;
    }
    return (
      <View style={[layoutStyles.screen, layoutStyles.content]}>
        <Notice accessibilityRole="alert">{state.error}</Notice>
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

  const { name, role, ...stored } = state;
  const { invite, storageError } = snapshot.replacement ?? stored;
  const reissuing = snapshot.pending;
  const feedback = linkFeedback?.snapshot === snapshot ? linkFeedback : snapshot.feedback;

  async function sendInviteLink(action: 'copy' | 'share') {
    const latest = getSnapshot();
    if (latest.pending) return;
    const { invite } = latest.replacement ?? stored;
    const showFeedback = (message: string, isError: boolean) =>
      setLinkFeedback({ snapshot: latest, message, isError });
    if (!isActive(invite)) {
      showFeedback('초대 링크가 만료됐어요.', true);
      return;
    }
    setLinkFeedback(null);
    try {
      if (action === 'copy') {
        const copied = await Clipboard.setStringAsync(invite.url, {
          android: { isSensitive: true },
        });
        showFeedback(
          copied ? '초대 링크를 복사했어요.' : '초대 링크를 복사하지 못했어요.',
          !copied,
        );
      } else {
        await Share.share({ message: invite.url });
      }
    } catch {
      showFeedback(
        action === 'copy' ? '초대 링크를 복사하지 못했어요.' : '공유 시트를 열지 못했어요.',
        true,
      );
    }
  }

  const activeInvite = isActive(invite) ? invite : null;

  return (
    <ScrollView style={layoutStyles.screen} contentContainerStyle={layoutStyles.content}>
      <Text style={textStyles.title} accessibilityRole="header">
        {name}
      </Text>
      {role === 'HOST' ? (
        <>
          {activeInvite ? (
            <Card style={styles.card}>
              <Text style={styles.url}>{maskedUrl(activeInvite.url)}</Text>
              <Text style={textStyles.caption}>{expiryText(activeInvite.expires_at)}</Text>
              <Button
                title="링크 복사"
                disabled={reissuing}
                onPress={() => sendInviteLink('copy')}
              />
              <Button
                title="공유하기"
                variant="secondary"
                disabled={reissuing}
                onPress={() => sendInviteLink('share')}
              />
            </Card>
          ) : invite || !storageError ? (
            <Text style={textStyles.secondary}>
              {invite ? '초대 링크가 만료됐어요.' : '기기에 저장된 초대 링크가 없어요.'}
            </Text>
          ) : null}
          {feedback ? (
            <Notice
              tone={feedback.isError ? 'error' : 'info'}
              accessibilityRole={feedback.isError ? 'alert' : undefined}
              accessibilityLiveRegion="polite"
            >
              {feedback.message}
            </Notice>
          ) : null}
          <Card style={styles.card}>
            <Text style={textStyles.secondary}>
              새 링크를 발급하면 이전 링크는 사용할 수 없어요.
            </Text>
            {/* 쓸 수 있는 링크가 없으면 재발급이 이 화면의 주요 행동이다. */}
            <Button
              title={reissuing ? '발급하는 중' : '초대 링크 재발급'}
              variant={activeInvite ? 'secondary' : 'primary'}
              disabled={reissuing}
              onPress={reissue}
            />
          </Card>
          {storageError ? (
            <Notice accessibilityRole="alert">
              {activeInvite
                ? '기기 보안 저장소에 접근하지 못했어요. 앱을 닫으면 이 링크가 사라질 수 있어요. 그때는 초대 링크를 다시 발급해 주세요.'
                : '기기 보안 저장소에 접근하지 못해 저장된 초대 링크를 불러오지 못했어요. 초대 링크를 다시 발급해 주세요.'}
            </Notice>
          ) : null}
        </>
      ) : (
        <Text style={textStyles.secondary}>방장에게 초대 링크를 요청해 주세요.</Text>
      )}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  card: { gap: spacing.md },
  /** 가린 초대 링크. 읽기 전용 값이라 보조 면에 둔다. */
  url: {
    ...typography.bodyStrong,
    overflow: 'hidden',
    padding: spacing.md,
    borderRadius: radius.sm,
    backgroundColor: colors.surfaceMuted,
    color: colors.text,
  },
});
