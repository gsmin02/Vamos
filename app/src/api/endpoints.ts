// api.md 5장의 엔드포인트마다 함수 하나. GET /i/{invite_token}은 브라우저가 여는 HTML 페이지라 함수가 없다.
// 화면은 이 함수만 쓰고 경로와 본문 형식은 여기에 둔다(plan.md 3.3).

import { sendRequest } from './client';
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
  DeviceRegistration,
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

/** 경로 템플릿. 끼워 넣는 값(ID, 초대 토큰)은 인코딩해 다른 경로로 새지 않게 한다. */
function path(strings: TemplateStringsArray, ...values: string[]): string {
  return values.reduce(
    (result, value, index) => result + encodeURIComponent(value) + strings[index + 1],
    strings[0],
  );
}

// 운영·기기

/** 서버 상태 — GET /health */
export function getHealth(): Promise<HealthStatus> {
  return sendRequest<HealthStatus>('GET', '/health');
}

/** 기기 등록과 토큰 발급 — POST /v1/devices */
export function registerDevice(): Promise<DeviceRegistration> {
  return sendRequest<DeviceRegistration>('POST', '/v1/devices');
}

// 여행방과 참여

/** 지역 목록(표시 순서) — GET /v1/regions */
export function listRegions(): Promise<{ regions: Region[] }> {
  return sendRequest<{ regions: Region[] }>('GET', '/v1/regions');
}

/** 여행방 생성. 요청자가 방장이 되고 초대 토큰 원문을 받는다 — POST /v1/trips */
export function createTrip(body: CreateTripRequest): Promise<CreateTripResponse> {
  return sendRequest<CreateTripResponse>('POST', '/v1/trips', { json: body });
}

/** 내 여행방 목록(최근 생성순) — GET /v1/trips */
export function listTrips(): Promise<{ trips: TripSummary[] }> {
  return sendRequest<{ trips: TripSummary[] }>('GET', '/v1/trips');
}

/** 여행방 상세 — GET /v1/trips/{trip_id} */
export function getTrip(tripId: string): Promise<Trip> {
  return sendRequest<Trip>('GET', path`/v1/trips/${tripId}`);
}

/** 초대 링크 재발급. 이전 링크는 무효가 된다 — POST /v1/trips/{trip_id}/invite */
export function reissueInvite(tripId: string): Promise<Invite> {
  return sendRequest<Invite>('POST', path`/v1/trips/${tripId}/invite`);
}

/** 닉네임으로 참여. 이미 멤버면 닉네임을 바꾸지 않고 여행방을 준다 — POST /v1/invites/{invite_token}/join */
export function joinTrip(inviteToken: string, body: JoinTripRequest): Promise<Trip> {
  return sendRequest<Trip>('POST', path`/v1/invites/${inviteToken}/join`, { json: body });
}

// 공유 항목

/** 공유 항목 저장. 외부 호출 없이 저장만 한다 — POST /v1/trips/{trip_id}/shares */
export function createShare(tripId: string, body: CreateShareRequest): Promise<CreatedShare> {
  return sendRequest<CreatedShare>('POST', path`/v1/trips/${tripId}/shares`, { json: body });
}

/** 공유 항목 목록(최근 생성순). status가 없으면 DISCARDED를 뺀 전체 — GET /v1/trips/{trip_id}/shares */
export function listShares(
  tripId: string,
  status?: readonly ShareStatus[],
): Promise<{ shares: Share[] }> {
  return sendRequest<{ shares: Share[] }>('GET', path`/v1/trips/${tripId}/shares`, {
    query: { status },
  });
}

/** 공유 항목 버리기 — POST /v1/shares/{share_id}/discard */
export function discardShare(shareId: string): Promise<Share> {
  return sendRequest<Share>('POST', path`/v1/shares/${shareId}/discard`);
}

/** 기본 해석. mode가 'ai'면 AI 재해석이다 — POST /v1/shares/{share_id}/resolve */
export function resolveShare(shareId: string, mode?: ResolveMode): Promise<ResolveResult> {
  return sendRequest<ResolveResult>('POST', path`/v1/shares/${shareId}/resolve`, {
    query: { mode },
  });
}

/** 검색어를 고쳐 다시 검색 — POST /v1/shares/{share_id}/search */
export function searchShare(shareId: string, body: SearchRequest): Promise<ResolveResult> {
  return sendRequest<ResolveResult>('POST', path`/v1/shares/${shareId}/search`, { json: body });
}

/** 장소 확정. 같은 장소의 후보가 있으면 출처만 더하고 merged가 true다 — POST /v1/shares/{share_id}/confirm */
export function confirmShare(
  shareId: string,
  body: ConfirmShareRequest,
): Promise<ConfirmShareResult> {
  return sendRequest<ConfirmShareResult>('POST', path`/v1/shares/${shareId}/confirm`, {
    json: body,
  });
}

// 후보, 의사 표시, 결과

/** 후보 목록 — GET /v1/trips/{trip_id}/candidates */
export function listCandidates(
  tripId: string,
  options: CandidateListOptions = {},
): Promise<{ candidates: CandidateSummary[] }> {
  return sendRequest<{ candidates: CandidateSummary[] }>(
    'GET',
    path`/v1/trips/${tripId}/candidates`,
    { query: { category: options.category, sort: options.sort } },
  );
}

/** 후보 상세 — GET /v1/candidates/{candidate_id} */
export function getCandidate(candidateId: string): Promise<CandidateDetail> {
  return sendRequest<CandidateDetail>('GET', path`/v1/candidates/${candidateId}`);
}

/** 범주·추천 이유 수정. patch에 값을 넣은 필드만 보낸다(D24) — PATCH /v1/candidates/{candidate_id} */
export function updateCandidate(
  candidateId: string,
  patch: CandidatePatch,
): Promise<CandidateSummary> {
  return sendRequest<CandidateSummary>('PATCH', path`/v1/candidates/${candidateId}`, {
    json: patch,
  });
}

/** 의사 표시 저장·변경 — PUT /v1/candidates/{candidate_id}/vote */
export function saveVote(candidateId: string, body: VoteRequest): Promise<VoteResult> {
  return sendRequest<VoteResult>('PUT', path`/v1/candidates/${candidateId}/vote`, { json: body });
}

/** 집계 결과 — GET /v1/trips/{trip_id}/results */
export function getResults(tripId: string): Promise<Results> {
  return sendRequest<Results>('GET', path`/v1/trips/${tripId}/results`);
}

/** 방장 확정 — POST /v1/candidates/{candidate_id}/confirm */
export function confirmCandidate(candidateId: string): Promise<CandidateSummary> {
  return sendRequest<CandidateSummary>('POST', path`/v1/candidates/${candidateId}/confirm`);
}

/** 방장 확정 취소 — DELETE /v1/candidates/{candidate_id}/confirm */
export function unconfirmCandidate(candidateId: string): Promise<CandidateSummary> {
  return sendRequest<CandidateSummary>('DELETE', path`/v1/candidates/${candidateId}/confirm`);
}

/** 범주별 확정 목록 — GET /v1/trips/{trip_id}/decisions */
export function getDecisions(tripId: string): Promise<DecisionGroup> {
  return sendRequest<DecisionGroup>('GET', path`/v1/trips/${tripId}/decisions`);
}

// 확장(Should)

/** 스크린샷 글자 인식 — POST /v1/trips/{trip_id}/screenshots */
export function uploadScreenshot(tripId: string, image: ScreenshotImage): Promise<ResolveResult> {
  const form = new FormData();
  // React Native의 FormData는 { uri, name, type } 객체를 파일로 보낸다. DOM 타입에는 이 형식이 없어 형을 바꾼다.
  form.append('image', image as unknown as Blob);
  return sendRequest<ResolveResult>('POST', path`/v1/trips/${tripId}/screenshots`, { form });
}

/** 의견 작성 — POST /v1/candidates/{candidate_id}/comments */
export function createComment(candidateId: string, body: CreateCommentRequest): Promise<Comment> {
  return sendRequest<Comment>('POST', path`/v1/candidates/${candidateId}/comments`, {
    json: body,
  });
}

/** 의견 목록(작성순) — GET /v1/candidates/{candidate_id}/comments */
export function listComments(candidateId: string): Promise<{ comments: Comment[] }> {
  return sendRequest<{ comments: Comment[] }>('GET', path`/v1/candidates/${candidateId}/comments`);
}
