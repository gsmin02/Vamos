import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Button, ScrollView, StyleSheet, Text, View } from 'react-native';

import { resolveShare } from '@/api/endpoints';
import { errorGuidance } from '@/api/error-guidance';
import type { PlaceSuggestion, ResolveResult } from '@/api/types';

import { CATEGORY_LABELS, SOURCE_LABELS, clueText } from './labels';
import { useLatestRequest } from './latest-request';

type Phase =
  | { kind: 'resolving' }
  | { kind: 'failed'; message: string }
  | { kind: 'result'; result: ResolveResult };

/** S6 장소 확인. 들어오면 공유 항목을 해석하고 검색 결과를 보여 준다(api.md 7.13). */
export function PlaceResolver({ shareId }: { shareId: string }) {
  const [phase, setPhase] = useState<Phase>({ kind: 'resolving' });
  const begin = useLatestRequest();

  const startResolve = useCallback(() => {
    const isCurrent = begin();
    resolveShare(shareId).then(
      (result) => {
        if (isCurrent()) setPhase({ kind: 'result', result });
      },
      (error: unknown) => {
        if (isCurrent()) setPhase({ kind: 'failed', message: errorGuidance(error) });
      },
    );
  }, [begin, shareId]);

  useEffect(startResolve, [startResolve]);

  if (phase.kind === 'resolving') {
    return (
      <View style={styles.progress}>
        <ActivityIndicator accessibilityLabel="장소를 찾는 중" />
        <Text style={styles.text}>장소를 찾고 있어요.</Text>
      </View>
    );
  }

  if (phase.kind === 'failed') {
    return (
      <View style={styles.content}>
        <Text style={styles.error} accessibilityRole="alert">
          {phase.message}
        </Text>
        <Button
          title="다시 시도"
          onPress={() => {
            setPhase({ kind: 'resolving' });
            startResolve();
          }}
        />
      </View>
    );
  }

  const { result } = phase;
  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      {result.suggestions.length > 0 ? (
        <Text style={styles.title} accessibilityRole="header">
          {SOURCE_LABELS[result.source_type]}에서 찾았어요
        </Text>
      ) : null}
      <Text style={styles.text}>
        {result.clues.length > 0
          ? `단서: ${result.clues.map(clueText).join(', ')}`
          : '찾은 단서가 없어요.'}
      </Text>
      {result.suggestions.slice(0, 5).map((suggestion) => (
        <SuggestionRow key={suggestion.provider_place_id} suggestion={suggestion} />
      ))}
    </ScrollView>
  );
}

function SuggestionRow({ suggestion }: { suggestion: PlaceSuggestion }) {
  const address = suggestion.road_address ?? suggestion.address;
  return (
    <View style={styles.card}>
      <Text style={styles.name}>{suggestion.name}</Text>
      <Text style={styles.text}>
        {suggestion.category_hint.map((category) => CATEGORY_LABELS[category]).join(', ')}
      </Text>
      {address ? <Text style={styles.text}>{address}</Text> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: '#f3f6fa' },
  content: { gap: 12, padding: 20 },
  progress: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: 12, padding: 20 },
  title: { fontSize: 18, fontWeight: '700', color: '#182a40' },
  text: { fontSize: 15, color: '#475b72' },
  error: { fontSize: 15, color: '#b3261e' },
  card: {
    gap: 4,
    padding: 16,
    borderWidth: 1,
    borderColor: '#dce4ee',
    borderRadius: 12,
    backgroundColor: '#fff',
  },
  name: { fontSize: 16, fontWeight: '700', color: '#182a40' },
});
