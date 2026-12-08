// api.md 5장에서 JSON 응답을 반환하는 엔드포인트의 함수. 화면은 함수만 쓰고 경로와 본문 형식은 여기에 둔다(plan.md 3.3).
// POST /v1/devices는 토큰 보관과 함께 auth/device-token.ts에 있다.
// GET /i/{invite_token}은 브라우저가 여는 HTML 페이지라 함수가 없다.

import { withDeviceToken } from '@/auth/device-token';

import { sendRequest, type HttpMethod, type RequestOptions } from './client';
import { ApiError } from './errors';
import type {
  CandidateDetail,
  CandidateListOptions,
  CandidatePatch,
  CandidateSummary,
  Comment,
  ConfirmShareRequest,
  ConfirmShareResult,
  CreateCommentRequest,
  CreatedShare,
  CreateShareRequest,
  CreateTripRequest,
  CreateTripResponse,
  DecisionGroup,
  HealthStatus,
  Invite,
  JoinTripRequest,
  Region,
  ResolveMode,
  ResolveResult,
  Results,
  ScreenshotImage,
  SearchRequest,
  Share,
  ShareStatus,
  Trip,
  TripSummary,
  VoteRequest,
  VoteResult,
} from './types';

/**
 * 경로 템플릿. 끼워 넣는 값(ID, 초대 토큰)은 인코딩해 다른 경로로 새지 않게 한다.
 * 빈 값과 점 세그먼트(., ..)는 인코딩해도 URL 정규화로 다른 경로가 되므로 보내지 않고 NOT_FOUND로 거절한다.
 * 상태는 그런 ID를 서버가 찾지 못할 때와 같은 404로 두어, 상태로 영구 거절을 가리는 호출부(공유 보관함)도 같게 처리한다.
 * 이 함수를 쓰는 엔드포인트 함수는 async라서 거절이 동기 예외가 아니라 거절된 Promise로 간다.
 */
function path(strings: TemplateStringsArray, ...values: string[]): string {
  if (values.some((value) => value === '' || value === '.' || value === '..')) {
    throw new ApiError('NOT_FOUND', '경로에 넣을 수 없는 값', 404);
  }
  return values.reduce(
    (result, value, index) => result + encodeURIComponent(value) + strings[index + 1],
    strings[0],
  );
}

/** 기기 토큰을 붙인 요청. api.md 2장의 권한이 '없음'인 엔드포인트만 빼고 모두 쓴다. */
function authorized<T>(method: HttpMethod, path: string, options: RequestOptions = {}): Promise<T> {
  return withDeviceToken((token, baseUrl) =>
    sendRequest<T>(method, path, { ...options, token, baseUrl }),
  );
}

// 운영

/** 서버 상태 — GET /health */
export function getHealth(): Promise<HealthStatus> {
  return sendRequest<HealthStatus>('GET', '/health');
}

// 여행방과 참여

/** 지역 목록(표시 순서) — GET /v1/regions */
export function listRegions(): Promise<{ regions: Region[] }> {
  return authorized<{ regions: Region[] }>('GET', '/v1/regions');
}

/** 여행방 생성. 요청자가 방장이 되고 초대 토큰 원문을 받는다 — POST /v1/trips */
export function createTrip(body: CreateTripRequest): Promise<CreateTripResponse> {
  return authorized<CreateTripResponse>('POST', '/v1/trips', { json: body });
}

/** 내 여행방 목록(최근 생성순) — GET /v1/trips */
export function listTrips(): Promise<{ trips: TripSummary[] }> {
  return authorized<{ trips: TripSummary[] }>('GET', '/v1/trips');
}

/** 여행방 상세 — GET /v1/trips/{trip_id} */
export async function getTrip(tripId: string): Promise<Trip> {
  return authorized<Trip>('GET', path`/v1/trips/${tripId}`);
}

/** 초대 링크 재발급. 이전 링크는 무효가 된다 — POST /v1/trips/{trip_id}/invite */
export async function reissueInvite(tripId: string): Promise<Invite> {
  return authorized<Invite>('POST', path`/v1/trips/${tripId}/invite`);
}

/** 닉네임으로 참여. 이미 멤버면 닉네임을 바꾸지 않고 여행방을 준다 — POST /v1/invites/{invite_token}/join */
export async function joinTrip(inviteToken: string, body: JoinTripRequest): Promise<Trip> {
  return authorized<Trip>('POST', path`/v1/invites/${inviteToken}/join`, { json: body });
}

// 공유 항목

// 공유 저장을 기다리는 앱의 제한 시간(NFR-001, D48). 저장 목표 2초에 통신 여유 3초를 더한다.
// 보관함은 한 번에 한 요청을 보내므로 응답 없는 요청이 뒤의 항목을 붙잡지 않게 한다.
// 넘기면 NETWORK_ERROR이고 보관함이 같은 요청 ID로 다시 보낸다(D22).
const CREATE_SHARE_TIMEOUT_MS = 5_000;

/** 공유 항목 저장. 외부 호출 없이 저장만 한다 — POST /v1/trips/{trip_id}/shares */
export async function createShare(
  tripId: string,
  body: CreateShareRequest,
  validateBody?: RequestOptions['validateBody'],
): Promise<CreatedShare> {
  return authorized<CreatedShare>('POST', path`/v1/trips/${tripId}/shares`, {
    json: body,
    validateBody,
    timeoutMs: CREATE_SHARE_TIMEOUT_MS,
  });
}

/** 공유 항목 목록(최근 생성순). status가 없으면 DISCARDED를 뺀 전체 — GET /v1/trips/{trip_id}/shares */
export async function listShares(
  tripId: string,
  status?: readonly ShareStatus[],
): Promise<{ shares: Share[] }> {
  return authorized<{ shares: Share[] }>('GET', path`/v1/trips/${tripId}/shares`, {
    query: { status },
  });
}

/** 공유 항목 버리기 — POST /v1/shares/{share_id}/discard */
export async function discardShare(shareId: string): Promise<Share> {
  return authorized<Share>('POST', path`/v1/shares/${shareId}/discard`);
}

// 장소 해석을 기다리는 앱의 제한 시간(NFR-001, D48). 서버의 시간 예산(기본 5초, AI 8초)에 통신 여유 3초를 더한다.
// 재검색은 서버 예산이 없고 장소 검색의 단계별 1초 제한과 1회 재시도를 따르므로(D43) 기본 해석과 같게 둔다.
// 넘기면 NETWORK_ERROR이고, S6은 다시 시도와 직접 검색을 보여 준다.
const RESOLVE_TIMEOUT_MS = 8_000;
const AI_RESOLVE_TIMEOUT_MS = 11_000;
const SEARCH_TIMEOUT_MS = 8_000;

/** 기본 해석. mode가 'ai'면 AI 재해석이다 — POST /v1/shares/{share_id}/resolve */
export async function resolveShare(shareId: string, mode?: ResolveMode): Promise<ResolveResult> {
  return authorized<ResolveResult>('POST', path`/v1/shares/${shareId}/resolve`, {
    query: { mode },
    timeoutMs: mode === 'ai' ? AI_RESOLVE_TIMEOUT_MS : RESOLVE_TIMEOUT_MS,
  });
}

/** 검색어를 고쳐 다시 검색 — POST /v1/shares/{share_id}/search */
export async function searchShare(shareId: string, body: SearchRequest): Promise<ResolveResult> {
  return authorized<ResolveResult>('POST', path`/v1/shares/${shareId}/search`, {
    json: body,
    timeoutMs: SEARCH_TIMEOUT_MS,
  });
}

/** 장소 확정. 같은 장소의 후보가 있으면 출처만 더하고 merged가 true다 — POST /v1/shares/{share_id}/confirm */
export async function confirmShare(
  shareId: string,
  body: ConfirmShareRequest,
): Promise<ConfirmShareResult> {
  return authorized<ConfirmShareResult>('POST', path`/v1/shares/${shareId}/confirm`, {
    json: body,
  });
}

// 후보, 의사 표시, 결과

/** 후보 목록 — GET /v1/trips/{trip_id}/candidates */
export async function listCandidates(
  tripId: string,
  options: CandidateListOptions = {},
): Promise<{ candidates: CandidateSummary[] }> {
  return authorized<{ candidates: CandidateSummary[] }>(
    'GET',
    path`/v1/trips/${tripId}/candidates`,
    { query: { category: options.category, sort: options.sort } },
  );
}

/** 후보 상세 — GET /v1/candidates/{candidate_id} */
export async function getCandidate(candidateId: string): Promise<CandidateDetail> {
  return authorized<CandidateDetail>('GET', path`/v1/candidates/${candidateId}`);
}

/** 범주·추천 이유 수정. patch에 값을 넣은 필드만 보낸다(D24) — PATCH /v1/candidates/{candidate_id} */
export async function updateCandidate(
  candidateId: string,
  patch: CandidatePatch,
): Promise<CandidateSummary> {
  return authorized<CandidateSummary>('PATCH', path`/v1/candidates/${candidateId}`, {
    json: patch,
  });
}

/** 의사 표시 저장·변경 — PUT /v1/candidates/{candidate_id}/vote */
export async function saveVote(candidateId: string, body: VoteRequest): Promise<VoteResult> {
  return authorized<VoteResult>('PUT', path`/v1/candidates/${candidateId}/vote`, { json: body });
}

/** 집계 결과 — GET /v1/trips/{trip_id}/results */
export async function getResults(tripId: string): Promise<Results> {
  return authorized<Results>('GET', path`/v1/trips/${tripId}/results`);
}

/** 방장 확정 — POST /v1/candidates/{candidate_id}/confirm */
export async function confirmCandidate(candidateId: string): Promise<CandidateSummary> {
  return authorized<CandidateSummary>('POST', path`/v1/candidates/${candidateId}/confirm`);
}

/** 방장 확정 취소 — DELETE /v1/candidates/{candidate_id}/confirm */
export async function unconfirmCandidate(candidateId: string): Promise<CandidateSummary> {
  return authorized<CandidateSummary>('DELETE', path`/v1/candidates/${candidateId}/confirm`);
}

/** 범주별 확정 목록 — GET /v1/trips/{trip_id}/decisions */
export async function getDecisions(tripId: string): Promise<DecisionGroup> {
  return authorized<DecisionGroup>('GET', path`/v1/trips/${tripId}/decisions`);
}

// 확장(Should)

/** 스크린샷 글자 인식 — POST /v1/trips/{trip_id}/screenshots */
export async function uploadScreenshot(
  tripId: string,
  image: ScreenshotImage,
): Promise<ResolveResult> {
  const form = new FormData();
  form.append('image', image, image.name);
  return authorized<ResolveResult>('POST', path`/v1/trips/${tripId}/screenshots`, { form });
}

/** 의견 작성 — POST /v1/candidates/{candidate_id}/comments */
export async function createComment(
  candidateId: string,
  body: CreateCommentRequest,
): Promise<Comment> {
  return authorized<Comment>('POST', path`/v1/candidates/${candidateId}/comments`, {
    json: body,
  });
}

/** 의견 목록(작성순) — GET /v1/candidates/{candidate_id}/comments */
export async function listComments(candidateId: string): Promise<{ comments: Comment[] }> {
  return authorized<{ comments: Comment[] }>('GET', path`/v1/candidates/${candidateId}/comments`);
}
