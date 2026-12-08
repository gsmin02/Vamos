import { useState } from 'react';
import {
  ActivityIndicator,
  Button,
  Linking,
  Pressable,
  ScrollView,
  Text,
  View,
} from 'react-native';

import { saveVote, updateCandidate } from '@/api/endpoints';
import { SOURCE_LABELS } from '@/resolve/labels';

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
    return <ActivityIndicator accessibilityLabel="후보 정보 불러오는 중" style={styles.loading} />;
  }
  if (state.kind === 'failed') {
    return (
      <View style={styles.content}>
        <Text accessibilityRole="alert" style={styles.error}>
          {state.message}
        </Text>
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
    <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
      <View style={styles.card}>
        <Text accessibilityRole="header" style={styles.title}>
          {detail.place.name}
        </Text>
        {address ? <Text style={styles.text}>{address}</Text> : null}
        <Text accessibilityRole="header" style={styles.heading}>
          출처
        </Text>
        {detail.sources.length === 0 && <Text style={styles.text}>등록된 출처가 없어요.</Text>}
        {detail.sources.map((source) => {
          const title = source.meta_title || SOURCE_LABELS[source.source_type];
          const url = safeSourceUrl(source.source_url);
          return url ? (
            <Pressable
              key={source.share_id}
              accessibilityRole="link"
              onPress={() => void openSource(url)}
            >
              <Text style={styles.link}>{title}</Text>
            </Pressable>
          ) : (
            <Text key={source.share_id} style={styles.text}>
              {title}
            </Text>
          );
        })}
        {linkError && (
          <Text accessibilityRole="alert" style={styles.error}>
            {linkError}
          </Text>
        )}
      </View>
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
      {errorMessage && (
        <Text accessibilityRole="alert" style={styles.error}>
          {errorMessage}
        </Text>
      )}
    </ScrollView>
  );
}
