import { useFocusEffect, useRouter } from 'expo-router';
import { useCallback, useRef, useState } from 'react';
import { ActivityIndicator, ScrollView, StyleSheet, Text, View } from 'react-native';

import { confirmShare, resolveShare, searchShare } from '@/api/endpoints';
import { errorGuidance } from '@/api/error-guidance';
import { ApiError } from '@/api/errors';
import type { Category, ConfirmShareResult, PlaceSuggestion, ResolveResult } from '@/api/types';
import { colors, spacing } from '@/theme/tokens';
import { Button } from '@/ui/button';
import { Card, cardStyles } from '@/ui/card';
import { Notice } from '@/ui/notice';
import { layoutStyles, textStyles } from '@/ui/styles';
import { TextField } from '@/ui/text-field';
import { Touchable } from '@/ui/touchable';

import { ConfirmForm } from './confirm-form';
import { CATEGORY_LABELS, FAIL_REASON_LABELS, SOURCE_LABELS, clueText } from './labels';
import { useLatestRequest } from './latest-request';
import { checkQuery } from './text';

const SEARCH_GUIDANCE = '장소 이름으로 다시 검색하거나 나중에 확인할 수 있어요.';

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
  // 다시 그리기 전에 들어온 연타도 막는다.
  // 검색과 저장은 동시에 시작하지 않아 늦은 검색 응답이 확정 화면을 덮지 않는다.
  const searchPending = useRef(false);
  const confirmPending = useRef(false);
  const begin = useLatestRequest();
  const resolving = phase.kind === 'resolving';
  const busy = searching || saving;

  const showResult = useCallback((result: ResolveResult) => {
    setPhase({ kind: 'result', result });
    setQueryText(result.query ?? '');
    setSelectedId(null);
    setSaveError(null);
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
      // 포커스를 잃어 무시한 검색 응답이 버튼을 계속 잠그지 않게 한다.
      searchPending.current = false;
      setSearching(false);
      if (resolving) startResolve();
    }, [resolving, startResolve]),
  );

  function search() {
    if (busy || searchPending.current || confirmPending.current) return;
    const checked = checkQuery(queryText);
    if ('error' in checked) {
      setQueryError(checked.error);
      return;
    }
    searchPending.current = true;
    setQueryError(null);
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

  /** 고른 장소를 확정한다. 검색어는 이 결과를 찾은 ResolveResult의 query다(api.md 7.15). */
  function confirm(
    place: PlaceSuggestion,
    query: string,
    categories: Category[],
    reason: string | null,
  ) {
    if (busy || searchPending.current || confirmPending.current) return;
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
      <View style={[layoutStyles.screen, styles.progress]}>
        <ActivityIndicator accessibilityLabel="장소를 찾는 중" color={colors.primary} />
        <Text style={textStyles.secondary}>장소를 찾고 있어요.</Text>
        <Button title="나중에" variant="ghost" onPress={leave} />
      </View>
    );
  }

  if (phase.kind === 'confirmed') {
    const { confirmed } = phase;
    return (
      <View style={[layoutStyles.screen, layoutStyles.content]}>
        <View style={styles.heading}>
          <Text
            style={textStyles.title}
            accessibilityRole="header"
            accessibilityLiveRegion="polite"
          >
            {confirmed.merged ? '이미 후보에 있어요. 출처를 추가했어요' : '후보에 저장했어요'}
          </Text>
          <Text style={textStyles.secondary}>출처 {confirmed.source_count}개</Text>
        </View>
        <Button
          title="후보 보기"
          onPress={() =>
            router.push({
              pathname: '/candidates/[candidateId]',
              params: { candidateId: confirmed.candidate_id },
            })
          }
        />
        <Button title="완료" variant="secondary" onPress={leave} />
      </View>
    );
  }

  const searchForm = (
    <Card>
      <Text style={textStyles.label}>검색어 고치기</Text>
      <TextField
        accessibilityLabel="검색어"
        value={queryText}
        onChangeText={setQueryText}
        onSubmitEditing={search}
        editable={!busy}
        invalid={queryError !== null}
        returnKeyType="search"
      />
      {queryError ? (
        <Text style={textStyles.fieldError} accessibilityRole="alert">
          {queryError}
        </Text>
      ) : null}
      <Button
        title={searching ? '검색하는 중' : '다시 검색'}
        variant="secondary"
        disabled={busy}
        onPress={search}
      />
    </Card>
  );

  if (phase.kind === 'failed' && phase.final) {
    return (
      <View style={[layoutStyles.screen, layoutStyles.content]}>
        <Notice accessibilityRole="alert">{phase.message}</Notice>
        <Button title="돌아가기" onPress={leave} />
      </View>
    );
  }

  if (phase.kind === 'failed') {
    return (
      <ScrollView style={layoutStyles.screen} contentContainerStyle={layoutStyles.content}>
        <Notice accessibilityRole="alert">{phase.message}</Notice>
        <Text style={textStyles.secondary}>{SEARCH_GUIDANCE}</Text>
        <Button title="다시 시도" disabled={busy} onPress={() => setPhase({ kind: 'resolving' })} />
        {searchForm}
        <Button title="나중에" variant="ghost" onPress={leave} />
      </ScrollView>
    );
  }

  const { result } = phase;
  const selected = result.suggestions.find((place) => place.provider_place_id === selectedId);
  const foundQuery = result.query;
  return (
    <ScrollView style={layoutStyles.screen} contentContainerStyle={layoutStyles.content}>
      <View style={styles.heading}>
        {result.status === 'NEEDS_CONFIRMATION' ? (
          <Text style={textStyles.title} accessibilityRole="header">
            {SOURCE_LABELS[result.source_type]}에서 찾았어요
          </Text>
        ) : (
          <View style={styles.heading}>
            <Text style={textStyles.title} accessibilityRole="header">
              장소를 찾지 못했어요
            </Text>
            {result.fail_reason ? (
              <Text style={textStyles.secondary}>{FAIL_REASON_LABELS[result.fail_reason]}</Text>
            ) : null}
            <Text style={textStyles.secondary}>{SEARCH_GUIDANCE}</Text>
          </View>
        )}
        <Text style={textStyles.secondary}>
          {result.clues.length > 0
            ? `단서: ${result.clues.map(clueText).join(', ')}`
            : '찾은 단서가 없어요.'}
        </Text>
      </View>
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
      <Button title="나중에" variant="ghost" disabled={saving} onPress={leave} />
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
    <Touchable
      accessibilityRole="radio"
      accessibilityLabel={suggestion.name}
      accessibilityState={{ checked, disabled }}
      disabled={disabled}
      onPress={onPress}
      style={[cardStyles.card, styles.suggestion, checked && cardStyles.selected]}
    >
      {/* 고른 장소는 테두리·면 색과 함께 앞의 동그라미로도 알린다. 색만으로 구분하지 않는다. */}
      <View style={[styles.radio, checked && styles.radioChecked]}>
        {checked ? <View style={styles.radioDot} /> : null}
      </View>
      <View style={styles.suggestionText}>
        <Text style={textStyles.subheading}>{suggestion.name}</Text>
        <Text style={checked ? textStyles.body : textStyles.secondary}>
          {suggestion.category_hint.map((category) => CATEGORY_LABELS[category]).join(', ')}
        </Text>
        {address ? (
          <Text style={checked ? textStyles.body : textStyles.secondary}>{address}</Text>
        ) : null}
      </View>
    </Touchable>
  );
}

const RADIO_SIZE = 22;

const styles = StyleSheet.create({
  progress: {
    alignItems: 'center',
    justifyContent: 'center',
    gap: spacing.md,
    padding: spacing.xl,
  },
  heading: { gap: spacing.xs },
  list: { gap: spacing.md },
  suggestion: { flexDirection: 'row', alignItems: 'flex-start', gap: spacing.md },
  suggestionText: { flex: 1, gap: spacing.xs },
  radio: {
    width: RADIO_SIZE,
    height: RADIO_SIZE,
    alignItems: 'center',
    justifyContent: 'center',
    borderWidth: 2,
    borderColor: colors.borderStrong,
    borderRadius: RADIO_SIZE / 2,
    backgroundColor: colors.surface,
  },
  radioChecked: { borderColor: colors.primary },
  radioDot: {
    width: RADIO_SIZE / 2,
    height: RADIO_SIZE / 2,
    borderRadius: RADIO_SIZE / 4,
    backgroundColor: colors.primary,
  },
});
