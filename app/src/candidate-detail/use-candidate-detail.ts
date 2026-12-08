import { useFocusEffect } from 'expo-router';
import { useCallback, useRef, useState } from 'react';

import { getCandidate } from '@/api/endpoints';
import { errorGuidance } from '@/api/error-guidance';
import { ApiError } from '@/api/errors';
import type { CandidateDetail } from '@/api/types';
import { useLatestRequest } from '@/resolve/latest-request';

type SaveKind = 'candidate' | 'vote';
/** 폼마다 따로 두는 리마운트 키. 저장에 성공한 폼만 서버 값으로 다시 초기화한다. */
type FormKeys = Record<SaveKind, number>;

type DetailState =
  | { kind: 'loading' }
  | { kind: 'failed'; message: string }
  | { kind: 'ready'; detail: CandidateDetail; keys: FormKeys };

type SaveOutcome = { success: true } | { success: false; error: unknown };
type PendingSave = { kind: SaveKind; outcome: Promise<SaveOutcome> };

// 같은 후보를 다시 열어도 진행 중인 쓰기 요청은 하나만 유지한다.
const pendingSaves = new Map<string, PendingSave>();

export function useCandidateDetail(candidateId: string) {
  const [state, setState] = useState<DetailState>({ kind: 'loading' });
  const [saving, setSaving] = useState<SaveKind | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [voteLocked, setVoteLocked] = useState(false);
  const watchSave = useRef<((pending: PendingSave) => void) | null>(null);
  const formKeys = useRef<FormKeys>({ candidate: 0, vote: 0 });
  const saveFailures = useRef(0);
  const begin = useLatestRequest();

  const load = useCallback(() => {
    const isCurrent = begin();
    const failuresAtStart = saveFailures.current;
    // 같은 후보를 이미 보여 주고 있으면 화면과 작성 중인 입력을 그대로 둔 채 다시 읽는다.
    const shown = (current: DetailState) =>
      current.kind === 'ready' && current.detail.candidate_id === candidateId;
    setState((current) => (shown(current) ? current : { kind: 'loading' }));
    return getCandidate(candidateId).then(
      (detail) => {
        if (!isCurrent()) return;
        // 조회를 시작한 뒤 저장이 실패했으면 그 잠금과 안내는 남긴다.
        // 저장 중 화면을 떠났다 돌아오면 복귀 조회가 저장 실패보다 늦게 올 수 있다.
        if (saveFailures.current === failuresAtStart) {
          setVoteLocked(false);
          setErrorMessage(null);
        }
        setState({ kind: 'ready', detail, keys: { ...formKeys.current } });
      },
      (error: unknown) => {
        if (!isCurrent()) return;
        const message = errorGuidance(error);
        setErrorMessage(message);
        setState((current) => (shown(current) ? current : { kind: 'failed', message }));
      },
    );
  }, [begin, candidateId]);

  useFocusEffect(
    useCallback(() => {
      function watch(pending: PendingSave) {
        setSaving(pending.kind);
        setErrorMessage(null);
        void pending.outcome.then((outcome) => {
          if (watchSave.current !== watch) return;
          if (outcome.success) {
            // 복귀 직후 조회가 저장 전 상태를 읽었어도 이 조회로 교체한다.
            // 저장한 폼만 새 값으로 초기화하고, 다시 읽을 때까지 저장 잠금을 유지한다.
            formKeys.current[pending.kind] += 1;
            void load().then(() => {
              if (watchSave.current === watch) setSaving(null);
            });
            return;
          }
          setSaving(null);
          saveFailures.current += 1;
          if (
            pending.kind === 'vote' &&
            outcome.error instanceof ApiError &&
            outcome.error.status === 409 &&
            outcome.error.code === 'CANDIDATE_LOCKED'
          ) {
            setVoteLocked(true);
          } else {
            setErrorMessage(errorGuidance(outcome.error));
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
    // 진행 중인 조회의 응답은 버린다. 저장 전 상태를 읽은 응답이 저장 실패 안내와 잠금을 지우지 않게 한다.
    // 저장에 성공하면 다시 읽는다.
    begin();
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

  return { state, load, save, saving, errorMessage, voteLocked };
}
