import { ApiError } from '@/api/errors';
import type { CreatedShare, FailReason, ShareStatus, SourceType } from '@/api/types';

const REJECTION_STATUS = {
  INVALID_URL: 400,
  INVALID_INPUT: 422,
  NOT_FOUND: 404,
  NOT_A_MEMBER: 403,
} as const;

export type RejectionCode = keyof typeof REJECTION_STATUS;

export function isRejectionCode(code: unknown): code is RejectionCode {
  return typeof code === 'string' && Object.hasOwn(REJECTION_STATUS, code);
}

export function isShareRejection(error: unknown): error is ApiError & { code: RejectionCode } {
  return (
    error instanceof ApiError &&
    isRejectionCode(error.code) &&
    REJECTION_STATUS[error.code] === error.status
  );
}

const SHARE_STATUSES: readonly ShareStatus[] = [
  'RECEIVED',
  'NEEDS_CONFIRMATION',
  'NEEDS_INPUT',
  'CONFIRMED',
  'DISCARDED',
];
const SOURCE_TYPES: readonly SourceType[] = [
  'INSTAGRAM',
  'NAVER_BLOG',
  'NAVER_MAP',
  'KAKAO_MAP',
  'SCREENSHOT',
  'OTHER',
];
const FAIL_REASONS: readonly FailReason[] = [
  'METADATA_UNAVAILABLE',
  'NO_CLUE',
  'NO_RESULT',
  'EXTERNAL_TIMEOUT',
];
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const UTC_TIMESTAMP = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|\+00:00)$/;

export function isCreatedShare(value: unknown, tripId: string): value is CreatedShare {
  return (
    isRecord(value) &&
    isUuid(value.share_id) &&
    isUuid(value.trip_id) &&
    value.trip_id === tripId &&
    oneOf(SHARE_STATUSES, value.status) &&
    oneOf(SOURCE_TYPES, value.source_type) &&
    isNullableString(value.source_url) &&
    isNullableString(value.shared_text) &&
    isNullableString(value.meta_title) &&
    Array.isArray(value.clues) &&
    value.clues.every(
      (clue: unknown) =>
        isRecord(clue) &&
        isNonemptyString(clue.name) &&
        isNullableString(clue.branch) &&
        isNullableString(clue.region),
    ) &&
    (value.fail_reason === null || oneOf(FAIL_REASONS, value.fail_reason)) &&
    (isUuid(value.candidate_id) || (value.candidate_id === null && value.status !== 'CONFIRMED')) &&
    isRecord(value.shared_by) &&
    isUuid(value.shared_by.user_id) &&
    isNonemptyString(value.shared_by.nickname) &&
    isTimestamp(value.created_at) &&
    isTimestamp(value.updated_at) &&
    typeof value.duplicate === 'boolean'
  );
}

function oneOf(values: readonly string[], value: unknown): boolean {
  return typeof value === 'string' && values.includes(value);
}

function isTimestamp(value: unknown): boolean {
  return (
    typeof value === 'string' && UTC_TIMESTAMP.test(value) && Number.isFinite(Date.parse(value))
  );
}

function isUuid(value: unknown): boolean {
  return typeof value === 'string' && UUID.test(value);
}

export function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

export function isNonemptyString(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0;
}

export function isNullableString(value: unknown): value is string | null {
  return value === null || typeof value === 'string';
}
