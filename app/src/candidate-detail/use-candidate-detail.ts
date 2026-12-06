import { useFocusEffect } from 'expo-router';
import { useCallback, useRef, useState } from 'react';

import { getCandidate } from '@/api/endpoints';
import { errorGuidance } from '@/api/error-guidance';
import { ApiError } from '@/api/errors';
import type { CandidateDetail } from '@/api/types';
import { useLatestRequest } from '@/resolve/latest-request';

type DetailState =
  | { kind: 'loading' }
  | { kind: 'failed'; message: string }
  | { kind: 'ready'; detail: CandidateDetail; revision: number };

type SaveOutcome = { success: true } | { success: false; error: unknown };
type SaveKind = 'candidate' | 'vote';
type PendingSave = { kind: SaveKind; outcome: Promise<SaveOutcome> };

// 같은 후보를 다시 열어도 진행 중인 쓰기 요청은 하나만 유지한다.
const pendingSaves = new Map<string, PendingSave>();

export function useCandidateDetail(candidateId: string) {
  const [state, setState] = useState<DetailState>({ kind: 'loading' });
  const [saving, setSaving] = useState<SaveKind | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [voteLocked, setVoteLocked] = useState(false);
  const watchSave = useRef<((pending: PendingSave) => void) | null>(null);
  const revision = useRef(0);
  const begin = useLatestRequest();

  const load = useCallback(() => {
    const isCurrent = begin();
    setVoteLocked(false);
    setState({ kind: 'loading' });
    getCandidate(candidateId).then(
      (detail) => {
        if (isCurrent()) setState({ kind: 'ready', detail, revision: ++revision.current });
      },
      (error: unknown) => {
        if (isCurrent()) setState({ kind: 'failed', message: errorGuidance(error) });
      },
    );
  }, [begin, candidateId]);

  useFocusEffect(
    useCallback(() => {
      function watch(pending: PendingSave) {
        setSaving(pending.kind);
        setSaveError(null);
        void pending.outcome.then((outcome) => {
          if (watchSave.current !== watch) return;
          setSaving(null);
          if (outcome.success) {
            // 복귀 직후 조회가 저장 전 상태를 읽었어도 이 조회로 교체한다.
            load();
          } else if (
            pending.kind === 'vote' &&
            outcome.error instanceof ApiError &&
            outcome.error.status === 409 &&
            outcome.error.code === 'CANDIDATE_LOCKED'
          ) {
            setVoteLocked(true);
          } else {
            setSaveError(errorGuidance(outcome.error));
          }
        });
      }

      watchSave.current = watch;
      load();
      const pending = pendingSaves.get(candidateId);
      if (pending) watch(pending);
      else setSaving(null);

      return () => {
        watchSave.current = null;
      };
    }, [candidateId, load]),
  );

  function save(kind: SaveKind, write: () => Promise<unknown>) {
    const watch = watchSave.current;
    if (!watch || pendingSaves.has(candidateId)) return;
    const outcome = Promise.resolve()
      .then(write)
      .then<SaveOutcome, SaveOutcome>(
        () => ({ success: true }),
        (error: unknown) => ({ success: false, error }),
      )
      .finally(() => pendingSaves.delete(candidateId));
    const pending = { kind, outcome };
    pendingSaves.set(candidateId, pending);
    watch(pending);
  }

  return { state, load, save, saving, saveError, voteLocked };
}
