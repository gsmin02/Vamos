import { useState } from 'react';
import { ActivityIndicator, Linking, ScrollView, Text, View } from 'react-native';

import { saveVote, updateCandidate } from '@/api/endpoints';
import { SOURCE_LABELS } from '@/resolve/labels';
import { colors } from '@/theme/tokens';
import { Button } from '@/ui/button';
import { Card } from '@/ui/card';
import { Notice } from '@/ui/notice';
import { layoutStyles, textStyles } from '@/ui/styles';
import { Touchable } from '@/ui/touchable';

import { CandidateEditor } from './candidate-editor';
import { styles } from './styles';
import { useCandidateDetail } from './use-candidate-detail';
import { VoteForm } from './vote-form';
import { VoteSummary } from './vote-summary';

function safeSourceUrl(value: string | null): string | null {
  if (!value || /[\p{White_Space}\p{Cc}\\]/u.test(value)) return null;
  // Require an explicit HTTP(S) authority before parsing. URL accepts some malformed forms.
  const authority = /^https?:\/\/([^/?#]+)/i.exec(value)?.[1];
  if (!authority || authority.includes('@')) return null;
  const url = value.replace(/^https?:/i, (scheme) => scheme.toLowerCase());
  try {
    return new URL(url).hostname ? url : null;
  } catch {
    return null;
  }
}

export function CandidateDetailScreen({ candidateId }: { candidateId: string }) {
  const { state, load, save, saving, errorMessage, voteLocked } = useCandidateDetail(candidateId);
  const [linkError, setLinkError] = useState<string | null>(null);

  if (state.kind === 'loading') {
    return (
      <ActivityIndicator
        accessibilityLabel="후보 정보 불러오는 중"
        color={colors.primary}
        style={layoutStyles.loading}
      />
    );
  }
  if (state.kind === 'failed') {
    return (
      <View style={[layoutStyles.screen, layoutStyles.content]}>
        <Notice accessibilityRole="alert">{state.message}</Notice>
        <Button title="다시 시도" onPress={() => void load()} />
      </View>
    );
  }

  const { detail, keys } = state;
  const locked = voteLocked || detail.status === 'CONFIRMED';
  const address = detail.place.road_address || detail.place.address;

  async function openSource(url: string) {
    setLinkError(null);
    try {
      await Linking.openURL(url);
    } catch {
      setLinkError('출처 링크를 열지 못했어요.');
    }
  }

  return (
    <ScrollView
      style={layoutStyles.screen}
      contentContainerStyle={layoutStyles.content}
      keyboardShouldPersistTaps="handled"
    >
      <Card style={styles.card}>
        <View style={styles.group}>
          <Text accessibilityRole="header" style={textStyles.title}>
            {detail.place.name}
          </Text>
          {address ? <Text style={textStyles.secondary}>{address}</Text> : null}
        </View>
        <View>
          <Text accessibilityRole="header" style={textStyles.label}>
            출처
          </Text>
          {detail.sources.length === 0 && (
            <Text style={textStyles.secondary}>등록된 출처가 없어요.</Text>
          )}
          {detail.sources.map((source) => {
            const title = source.meta_title || SOURCE_LABELS[source.source_type];
            const url = safeSourceUrl(source.source_url);
            // 누름 영역은 줄 전체에 잡는다. 제목이 한두 글자여도 너비가 44pt보다 줄지 않는다.
            return url ? (
              <Touchable
                key={source.share_id}
                accessibilityRole="link"
                onPress={() => void openSource(url)}
                style={layoutStyles.linkRowFull}
              >
                <Text style={textStyles.link}>{title}</Text>
              </Touchable>
            ) : (
              <View key={source.share_id} style={layoutStyles.linkRowFull}>
                <Text style={textStyles.body}>{title}</Text>
              </View>
            );
          })}
          {linkError && <Notice accessibilityRole="alert">{linkError}</Notice>}
        </View>
      </Card>
      <CandidateEditor
        key={keys.candidate}
        categories={detail.categories}
        reason={detail.reason}
        disabled={saving !== null}
        saving={saving === 'candidate'}
        onSave={(patch) => save('candidate', () => updateCandidate(candidateId, patch))}
      />
      <VoteForm
        key={`${keys.vote}-${locked}`}
        myVote={detail.my_vote}
        disabled={saving !== null}
        locked={locked}
        saving={saving === 'vote'}
        onSave={(vote) => save('vote', () => saveVote(candidateId, vote))}
      />
      <VoteSummary
        votes={detail.votes}
        hard_reasons={detail.hard_reasons}
        hard_memos={detail.hard_memos}
      />
      {errorMessage && <Notice accessibilityRole="alert">{errorMessage}</Notice>}
    </ScrollView>
  );
}
