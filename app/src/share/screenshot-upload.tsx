import { useRouter } from 'expo-router';
import { useRef, useState } from 'react';
import { ActivityIndicator, Button, StyleSheet, Text, View } from 'react-native';

import { uploadScreenshot } from '@/api/endpoints';
import { errorGuidance } from '@/api/error-guidance';
import { ApiError } from '@/api/errors';
import type { ResolveResult, ScreenshotImage } from '@/api/types';
import { useLatestRequest } from '@/resolve/latest-request';

import { pickScreenshot } from './screenshot';

const UNAVAILABLE_GUIDANCE =
  '스크린샷의 글자를 읽지 못했어요. 같은 이미지를 다시 올리거나 장소명을 입력해 주세요.';
const NO_CLUE_GUIDANCE =
  '스크린샷에서 글자나 장소 단서를 찾지 못했어요. 장소 확인에서 장소 이름으로 직접 검색해 주세요.';
const PICK_FAILED_GUIDANCE = '이미지를 열지 못했어요. 다시 시도해 주세요.';
// 같은 이미지를 다시 올려도 결과가 같은 오류다.
const FINAL_ERRORS: readonly string[] = ['INVALID_IMAGE', 'NOT_FOUND', 'NOT_A_MEMBER'];

// 실패·저장 상태는 대상 여행방을 함께 둔다. 다시 올리기는 그 여행방으로 보낸다.
type Status =
  | { kind: 'idle' }
  | { kind: 'uploading' }
  | {
      kind: 'failed';
      tripId: string;
      message: string;
      retry: ScreenshotImage | null;
      placeName: boolean;
    }
  | { kind: 'saved'; tripId: string; result: ResolveResult };

function failure(error: unknown, tripId: string, image: ScreenshotImage): Status {
  if (error instanceof ApiError && error.code === 'EXTERNAL_UNAVAILABLE') {
    // 글자 인식 장애. 공유 항목은 만들어지지 않았고 이미지는 기기에 있다(D27).
    return { kind: 'failed', tripId, message: UNAVAILABLE_GUIDANCE, retry: image, placeName: true };
  }
  const final = error instanceof ApiError && FINAL_ERRORS.includes(error.code);
  return {
    kind: 'failed',
    tripId,
    message: errorGuidance(error),
    retry: final ? null : image,
    placeName: false,
  };
}

type Props = {
  /** 고른 여행방. 없으면 올릴 수 없다. */
  tripId: string | null;
  /** 장소명 탭으로 옮긴다. */
  onEnterPlaceName: () => void;
};

/** S5 스크린샷 올리기(FR-008, US-06). 글자를 인식해 만든 공유 항목은 S6 장소 확인으로 이어 간다(api.md 7.23). */
export function ScreenshotUpload({ tripId, onEnterPlaceName }: Props) {
  const router = useRouter();
  const [status, setStatus] = useState<Status>({ kind: 'idle' });
  // 다시 그리기 전에 들어온 연타와 피커가 열린 동안의 입력을 막는다.
  const pending = useRef(false);
  const begin = useLatestRequest();
  const uploading = status.kind === 'uploading';

  // 다른 여행방을 고르면 이전 여행방의 안내와 다시 올릴 이미지를 지운다.
  // 올리는 동안 바꿨다면 응답이 온 뒤 지운다.
  if ((status.kind === 'failed' || status.kind === 'saved') && status.tripId !== tripId) {
    setStatus({ kind: 'idle' });
  }

  function openPlace(shareId: string) {
    router.push({ pathname: '/shares/[shareId]', params: { shareId } });
  }

  function upload(targetTripId: string, image: ScreenshotImage) {
    pending.current = true;
    setStatus({ kind: 'uploading' });
    const isCurrent = begin();
    uploadScreenshot(targetTripId, image).then(
      (result) => {
        pending.current = false;
        setStatus({ kind: 'saved', tripId: targetTripId, result });
        // 화면을 떠난 뒤 받은 응답이면 이동하지 않고 카드로만 알린다.
        if (isCurrent()) openPlace(result.share_id);
      },
      (error: unknown) => {
        pending.current = false;
        setStatus(failure(error, targetTripId, image));
      },
    );
  }

  async function choose() {
    if (tripId === null || pending.current) return;
    pending.current = true;
    let picked: Awaited<ReturnType<typeof pickScreenshot>>;
    try {
      picked = await pickScreenshot();
    } catch {
      picked = { error: PICK_FAILED_GUIDANCE };
    }
    pending.current = false;
    if (picked === null) return;
    if ('error' in picked) {
      setStatus({
        kind: 'failed',
        tripId,
        message: picked.error,
        retry: null,
        placeName: false,
      });
      return;
    }
    upload(tripId, picked.image);
  }

  function retry(targetTripId: string, image: ScreenshotImage) {
    if (pending.current) return;
    upload(targetTripId, image);
  }

  return (
    <View style={styles.card}>
      <Text style={styles.title}>스크린샷으로 찾기</Text>
      <Text style={styles.hint}>장소명이 보이는 JPG·PNG 이미지(10MB 이하)를 올려 주세요.</Text>
      {uploading ? (
        <View style={styles.progress} accessibilityLiveRegion="polite">
          <ActivityIndicator accessibilityLabel="스크린샷을 읽는 중" />
          <Text style={styles.hint}>스크린샷의 글자를 읽고 있어요.</Text>
        </View>
      ) : null}
      {status.kind === 'failed' ? (
        <>
          <Text style={styles.error} accessibilityRole="alert">
            {status.message}
          </Text>
          {status.retry ? (
            <Button
              title="같은 이미지 다시 올리기"
              onPress={() => status.retry && retry(status.tripId, status.retry)}
            />
          ) : null}
          {status.placeName ? (
            <Button
              title="장소명 입력하기"
              onPress={() => {
                setStatus({ kind: 'idle' });
                onEnterPlaceName();
              }}
            />
          ) : null}
        </>
      ) : null}
      {status.kind === 'saved' ? (
        <View accessibilityLiveRegion="polite">
          {status.result.status === 'NEEDS_INPUT' && status.result.fail_reason === 'NO_CLUE' ? (
            <>
              <Text style={styles.hint}>{NO_CLUE_GUIDANCE}</Text>
              <Button title="직접 검색하기" onPress={() => openPlace(status.result.share_id)} />
            </>
          ) : (
            <>
              <Text style={styles.hint}>스크린샷을 저장했어요.</Text>
              <Button title="장소 확인하기" onPress={() => openPlace(status.result.share_id)} />
            </>
          )}
        </View>
      ) : null}
      <Button
        title="스크린샷 고르기"
        disabled={tripId === null || uploading}
        onPress={() => void choose()}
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
  title: { fontSize: 16, fontWeight: '700', color: '#182a40' },
  hint: { fontSize: 14, color: '#475b72' },
  error: { fontSize: 14, color: '#b3261e' },
  progress: { flexDirection: 'row', alignItems: 'center', gap: 8 },
});
