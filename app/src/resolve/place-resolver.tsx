import { useFocusEffect, useRouter } from 'expo-router';
import { useCallback, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Button,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';

import { confirmShare, resolveShare, searchShare } from '@/api/endpoints';
import { errorGuidance } from '@/api/error-guidance';
import { ApiError } from '@/api/errors';
import type { Category, ConfirmShareResult, PlaceSuggestion, ResolveResult } from '@/api/types';

import { ConfirmForm } from './confirm-form';
import { CATEGORY_LABELS, FAIL_REASON_LABELS, SOURCE_LABELS, clueText } from './labels';
import { useLatestRequest } from './latest-request';
import { checkQuery } from './text';

const SEARCH_GUIDANCE = '장소 이름으로 다시 검색하거나 나중에 확인할 수 있어요.';
const AI_FAILED_GUIDANCE = errorGuidance(new ApiError('AI_NO_RESULT', '', 422));
// 서버의 AI 재해석 예산 8초(NFR-001)에 왕복 여유를 더한 시간. 넘으면 응답을 기다리지 않고 직접 검색을 안내한다(D48).
export const AI_WAIT_MS = 10_000;

// 다음 행동이 직접 검색인 AI 재해석 실패다. 그 밖의 오류는 공통 안내를 따른다(D48).
const AI_FAILED_ERRORS: readonly string[] = [
  'AI_NO_RESULT',
  'NETWORK_ERROR',
  'UNEXPECTED_RESPONSE',
];

function isAiFailure(error: unknown): boolean {
  if (!(error instanceof ApiError)) return false;
  return AI_FAILED_ERRORS.includes(error.code) || (error.status !== null && error.status >= 500);
}

// 항목이 없거나, 멤버가 아니거나, 이미 확정·버린 항목이다. 다시 해석·검색해도 같다(api.md 3장, 8.1).
const FINAL_ERRORS: readonly string[] = ['NOT_FOUND', 'NOT_A_MEMBER', 'INVALID_STATE'];
// 확정의 INVALID_STATE는 항목이 NEEDS_INPUT으로 바뀐 때도 오므로 다시 검색하면 이어 갈 수 있다(api.md 8.1).
const FINAL_CONFIRM_ERRORS: readonly string[] = ['NOT_FOUND', 'NOT_A_MEMBER'];

function isFinalError(error: unknown, codes = FINAL_ERRORS): boolean {
  return error instanceof ApiError && codes.includes(error.code);
}

type Phase =
  | { kind: 'resolving' }
  | { kind: 'failed'; message: string; final: boolean }
  | { kind: 'result'; result: ResolveResult }
  | { kind: 'confirmed'; confirmed: ConfirmShareResult };

/** S6 장소 확인. 들어오면 공유 항목을 해석하고 검색 결과를 보여 준다(api.md 7.13). */
export function PlaceResolver({ shareId }: { shareId: string }) {
  const router = useRouter();
  const [phase, setPhase] = useState<Phase>({ kind: 'resolving' });
  const [queryText, setQueryText] = useState('');
  const [queryError, setQueryError] = useState<string | null>(null);
  const [searching, setSearching] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [aiRunning, setAiRunning] = useState(false);
  const [aiError, setAiError] = useState<string | null>(null);
  // 다시 그리기 전에 들어온 연타도 막는다.
  // 검색과 저장은 동시에 시작하지 않아 늦은 검색 응답이 확정 화면을 덮지 않는다.
  const searchPending = useRef(false);
  const confirmPending = useRef(false);
  const aiPending = useRef(false);
  const aiTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const begin = useLatestRequest();
  const resolving = phase.kind === 'resolving';
  const busy = searching || saving || aiRunning;
  const pending = () => searchPending.current || confirmPending.current || aiPending.current;

  const showResult = useCallback((result: ResolveResult) => {
    setPhase({ kind: 'result', result });
    setQueryText(result.query ?? '');
    setSelectedId(null);
    setSaveError(null);
    setAiError(null);
  }, []);

  const startResolve = useCallback(() => {
    const isCurrent = begin();
    setQueryError(null);
    resolveShare(shareId).then(
      (result) => {
        if (isCurrent()) showResult(result);
      },
      (error: unknown) => {
        if (isCurrent()) {
          setPhase({ kind: 'failed', message: errorGuidance(error), final: isFinalError(error) });
        }
      },
    );
  }, [begin, shareId, showResult]);

  useFocusEffect(
    useCallback(() => {
      // 포커스를 잃어 무시한 검색·AI 재해석 응답이 버튼을 계속 잠그지 않게 한다.
      searchPending.current = false;
      setSearching(false);
      aiPending.current = false;
      setAiRunning(false);
      if (resolving) startResolve();
      return () => clearTimeout(aiTimer.current);
    }, [resolving, startResolve]),
  );

  function search() {
    if (busy || pending()) return;
    const checked = checkQuery(queryText);
    if ('error' in checked) {
      setQueryError(checked.error);
      return;
    }
    searchPending.current = true;
    setQueryError(null);
    setAiError(null);
    setSearching(true);
    const isCurrent = begin();
    searchShare(shareId, { query: checked.query }).then(
      (result) => {
        if (!isCurrent()) return;
        searchPending.current = false;
        setSearching(false);
        showResult(result);
      },
      (error: unknown) => {
        if (!isCurrent()) return;
        searchPending.current = false;
        setSearching(false);
        if (isFinalError(error)) {
          setPhase({ kind: 'failed', message: errorGuidance(error), final: true });
        } else {
          setQueryError(errorGuidance(error));
        }
      },
    );
  }

  /**
   * AI 재해석(api.md 7.13, FR-007). 찾으면 결과를 바꾸고, 못 찾으면 보던 결과를 그대로 두고 직접 검색을 안내한다(D25).
   * 서버 예산을 넘겨도 응답이 없으면 기다리지 않는다(NFR-001). 늦게 온 응답은 반영하지 않는다.
   */
  function retryWithAi() {
    if (busy || pending()) return;
    aiPending.current = true;
    setAiRunning(true);
    setAiError(null);
    setQueryError(null);
    const isCurrent = begin();
    const finish = () => {
      clearTimeout(aiTimer.current);
      aiPending.current = false;
      setAiRunning(false);
    };
    aiTimer.current = setTimeout(() => {
      if (!isCurrent()) return;
      begin();
      finish();
      setAiError(AI_FAILED_GUIDANCE);
    }, AI_WAIT_MS);
    resolveShare(shareId, 'ai').then(
      (result) => {
        if (!isCurrent()) return;
        finish();
        showResult(result);
      },
      (error: unknown) => {
        if (!isCurrent()) return;
        finish();
        if (isFinalError(error)) {
          setPhase({ kind: 'failed', message: errorGuidance(error), final: true });
        } else if (isAiFailure(error)) {
          // AI_NO_RESULT, 연결 실패, 서버·외부 장애, 계약 밖 응답 모두 다음 행동이 직접 검색이다(D25).
          setAiError(AI_FAILED_GUIDANCE);
        } else {
          // 호출 한도, 인증 실패 등은 다른 요청과 같이 안내한다.
          setAiError(errorGuidance(error));
        }
      },
    );
  }

  /** 고른 장소를 확정한다. 검색어는 이 결과를 찾은 ResolveResult의 query다(api.md 7.15). */
  function confirm(
    place: PlaceSuggestion,
    query: string,
    categories: Category[],
    reason: string | null,
  ) {
    if (busy || pending()) return;
    // 라우트는 shareId를 키로 사용한다. 이 항목의 확정 결과는 포커스를 잃어도 유지한다.
    confirmPending.current = true;
    setSaving(true);
    setSaveError(null);
    confirmShare(shareId, {
      provider: place.provider,
      provider_place_id: place.provider_place_id,
      query,
      categories,
      reason,
    }).then(
      (confirmed) => {
        confirmPending.current = false;
        setSaving(false);
        setPhase({ kind: 'confirmed', confirmed });
      },
      (error: unknown) => {
        confirmPending.current = false;
        setSaving(false);
        if (isFinalError(error, FINAL_CONFIRM_ERRORS)) {
          setPhase({ kind: 'failed', message: errorGuidance(error), final: true });
        } else {
          setSaveError(errorGuidance(error));
        }
      },
    );
  }

  function leave() {
    if (router.canGoBack()) router.back();
    else router.replace('/');
  }

  if (phase.kind === 'resolving') {
    return (
      <View style={styles.progress}>
        <ActivityIndicator accessibilityLabel="장소를 찾는 중" />
        <Text style={styles.text}>장소를 찾고 있어요.</Text>
        <Button title="나중에" onPress={leave} />
      </View>
    );
  }

  if (phase.kind === 'confirmed') {
    const { confirmed } = phase;
    return (
      <View style={styles.content}>
        <Text style={styles.title} accessibilityRole="header" accessibilityLiveRegion="polite">
          {confirmed.merged ? '이미 후보에 있어요. 출처를 추가했어요' : '후보에 저장했어요'}
        </Text>
        <Text style={styles.text}>출처 {confirmed.source_count}개</Text>
        <Button title="완료" onPress={leave} />
      </View>
    );
  }

  const searchForm = (
    <View style={styles.card}>
      <Text style={styles.label}>검색어 고치기</Text>
      {aiError ? (
        <Text style={styles.error} accessibilityRole="alert">
          {aiError}
        </Text>
      ) : null}
      <TextInput
        accessibilityLabel="검색어"
        value={queryText}
        onChangeText={setQueryText}
        onSubmitEditing={search}
        editable={!busy}
        returnKeyType="search"
        style={styles.input}
      />
      {queryError ? (
        <Text style={styles.error} accessibilityRole="alert">
          {queryError}
        </Text>
      ) : null}
      <Button title={searching ? '검색하는 중' : '다시 검색'} disabled={busy} onPress={search} />
    </View>
  );

  if (phase.kind === 'failed' && phase.final) {
    return (
      <View style={styles.content}>
        <Text style={styles.error} accessibilityRole="alert">
          {phase.message}
        </Text>
        <Button title="돌아가기" onPress={leave} />
      </View>
    );
  }

  if (phase.kind === 'failed') {
    return (
      <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
        <Text style={styles.error} accessibilityRole="alert">
          {phase.message}
        </Text>
        <Text style={styles.text}>{SEARCH_GUIDANCE}</Text>
        <Button title="다시 시도" disabled={busy} onPress={() => setPhase({ kind: 'resolving' })} />
        {searchForm}
        <Button title="나중에" onPress={leave} />
      </ScrollView>
    );
  }

  const { result } = phase;
  const selected = result.suggestions.find((place) => place.provider_place_id === selectedId);
  const foundQuery = result.query;
  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      {result.status === 'NEEDS_CONFIRMATION' ? (
        <Text style={styles.title} accessibilityRole="header">
          {SOURCE_LABELS[result.source_type]}에서 찾았어요
        </Text>
      ) : (
        <View>
          <Text style={styles.title} accessibilityRole="header">
            장소를 찾지 못했어요
          </Text>
          {result.fail_reason ? (
            <Text style={styles.text}>{FAIL_REASON_LABELS[result.fail_reason]}</Text>
          ) : null}
          <Text style={styles.text}>{SEARCH_GUIDANCE}</Text>
        </View>
      )}
      <Text style={styles.text}>
        {result.clues.length > 0
          ? `단서: ${result.clues.map(clueText).join(', ')}`
          : '찾은 단서가 없어요.'}
      </Text>
      {result.suggestions.length > 0 ? (
        <View accessibilityRole="radiogroup" style={styles.list}>
          {result.suggestions.slice(0, 5).map((suggestion) => (
            <SuggestionRow
              key={suggestion.provider_place_id}
              suggestion={suggestion}
              checked={suggestion.provider_place_id === selectedId}
              disabled={busy}
              onPress={() => {
                setSelectedId(suggestion.provider_place_id);
                setSaveError(null);
              }}
            />
          ))}
        </View>
      ) : null}
      {selected && foundQuery !== null ? (
        <ConfirmForm
          key={selected.provider_place_id}
          categoryHint={selected.category_hint}
          disabled={busy}
          saving={saving}
          error={saveError}
          onSubmit={(categories, reason) => confirm(selected, foundQuery, categories, reason)}
        />
      ) : null}

      {searchForm}
      {aiRunning ? (
        <View style={styles.aiProgress} accessibilityLiveRegion="polite">
          <ActivityIndicator accessibilityLabel="AI로 다시 찾는 중" />
          <Text style={styles.text}>AI로 단서를 다시 찾고 있어요.</Text>
        </View>
      ) : null}
      <Button title="AI로 다시 찾기" disabled={busy} onPress={retryWithAi} />
      <Button title="나중에" disabled={saving} onPress={leave} />
    </ScrollView>
  );
}

type SuggestionRowProps = {
  suggestion: PlaceSuggestion;
  checked: boolean;
  disabled: boolean;
  onPress: () => void;
};

function SuggestionRow({ suggestion, checked, disabled, onPress }: SuggestionRowProps) {
  const address = suggestion.road_address ?? suggestion.address;
  return (
    <Pressable
      accessibilityRole="radio"
      accessibilityLabel={suggestion.name}
      accessibilityState={{ checked, disabled }}
      disabled={disabled}
      onPress={onPress}
      style={[styles.card, checked && styles.cardChecked]}
    >
      <Text style={styles.name}>{suggestion.name}</Text>
      <Text style={styles.text}>
        {suggestion.category_hint.map((category) => CATEGORY_LABELS[category]).join(', ')}
      </Text>
      {address ? <Text style={styles.text}>{address}</Text> : null}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: '#f3f6fa' },
  content: { gap: 12, padding: 20 },
  progress: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: 12, padding: 20 },
  aiProgress: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  title: { fontSize: 18, fontWeight: '700', color: '#182a40' },
  text: { fontSize: 15, color: '#475b72' },
  label: { fontSize: 15, fontWeight: '600', color: '#182a40' },
  error: { fontSize: 15, color: '#b3261e' },
  card: {
    gap: 4,
    padding: 16,
    borderWidth: 1,
    borderColor: '#dce4ee',
    borderRadius: 12,
    backgroundColor: '#fff',
  },
  cardChecked: { borderColor: '#1456ad', borderWidth: 2 },
  list: { gap: 12 },
  name: { fontSize: 16, fontWeight: '700', color: '#182a40' },
  input: {
    borderWidth: 1,
    borderColor: '#b8c6d6',
    borderRadius: 8,
    padding: 10,
    fontSize: 16,
    color: '#182a40',
  },
});
