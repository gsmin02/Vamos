import { File, Paths } from 'expo-file-system';

import {
  isRejectionCode,
  isRecord,
  isNullableString,
  isNonemptyString,
  type RejectionCode,
} from './share-response';

export type OutboxItem = {
  client_request_id: string;
  /** 여행방을 아직 고르지 않은 받은 공유는 null이다. 보내지 않고 기기에만 둔다(NFR-002, D48). */
  trip_id: string | null;
  url: string | null;
  text: string | null;
  rejection?: RejectionCode;
};

type Issue = 'damaged' | 'io';
type Snapshot = { revision: number; items: OutboxItem[] };
type Slot = { file: File; snapshot?: Snapshot; issue?: Issue };

const OUTBOX = 'vamos.share-outbox.json';
const BACKUP = 'vamos.share-outbox.backup.json';
const TEMP = 'vamos.share-outbox.tmp.json';

function readSlot(file: File): Slot {
  let raw: string;
  try {
    if (!file.exists) return { file };
    raw = file.textSync();
  } catch {
    return { file, issue: 'io' };
  }

  try {
    const data: unknown = JSON.parse(raw);
    // 이전 앱의 보관함은 버전 번호가 없는 배열이다.
    const revision = Array.isArray(data) ? 0 : isRecord(data) ? data.revision : null;
    const rows: unknown = Array.isArray(data) ? data : isRecord(data) ? data.items : null;
    if (
      typeof revision !== 'number' ||
      !Number.isSafeInteger(revision) ||
      revision < 0 ||
      !Array.isArray(rows)
    ) {
      return { file, issue: 'damaged' };
    }
    const items = rows.filter(isOutboxItem);
    return {
      file,
      snapshot: { revision, items },
      issue: items.length === rows.length ? undefined : 'damaged',
    };
  } catch {
    return { file, issue: 'damaged' };
  }
}

function isOutboxItem(value: unknown): value is OutboxItem {
  return (
    isRecord(value) &&
    isNonemptyString(value.client_request_id) &&
    (isNonemptyString(value.trip_id) ||
      (value.trip_id === null && value.rejection === undefined)) &&
    isNullableString(value.url) &&
    isNullableString(value.text) &&
    (value.rejection === undefined || isRejectionCode(value.rejection))
  );
}

function readSnapshot() {
  const primary = readSlot(new File(Paths.document, OUTBOX));
  const backup = readSlot(new File(Paths.document, BACKUP));
  const [latest, other] =
    (primary.snapshot?.revision ?? -1) >= (backup.snapshot?.revision ?? -1)
      ? [primary, backup]
      : [backup, primary];
  const issue =
    primary.issue === 'io' || backup.issue === 'io' ? 'io' : (primary.issue ?? backup.issue);
  return {
    items: latest.snapshot?.items ?? [],
    revision: latest.snapshot?.revision ?? 0,
    destination: other.file,
    issue,
  };
}

export function readOutbox() {
  const { items, issue } = readSnapshot();
  return { items, issue };
}

export function updateOutbox(update: (items: OutboxItem[]) => OutboxItem[]): void {
  const { items, issue, revision, destination } = readSnapshot();
  // 읽기 실패가 새 스냅샷을 가렸을 수도 있으므로 그 파일을 덮어쓰지 않는다.
  if (issue === 'io') throw new Error('Unable to read the share outbox');

  // 교체 중에도 직전 정상본은 다른 파일에 남는다.
  const temp = new File(Paths.document, TEMP);
  temp.writeSync(JSON.stringify({ revision: revision + 1, items: update(items) }));
  temp.moveSync(destination, { overwrite: true });
}
