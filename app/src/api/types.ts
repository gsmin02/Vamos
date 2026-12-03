// API 계약(docs/api.md)의 타입. 필드 이름은 계약대로 snake_case다.
// ID는 UUID 문자열, 일시는 ISO 8601 UTC 문자열, 날짜는 "YYYY-MM-DD" 문자열이다.
// 응답은 필드를 생략하지 않고 값이 없으면 null이다. 요청의 선택 필드(?)는 생략과 null이 같은 뜻이다(D24).

// 4장 값 목록

export type Role = 'HOST' | 'MEMBER';
export type SourceType =
  'INSTAGRAM' | 'NAVER_BLOG' | 'NAVER_MAP' | 'KAKAO_MAP' | 'SCREENSHOT' | 'OTHER';
export type ShareStatus =
  'RECEIVED' | 'NEEDS_CONFIRMATION' | 'NEEDS_INPUT' | 'CONFIRMED' | 'DISCARDED';
export type FailReason = 'METADATA_UNAVAILABLE' | 'NO_CLUE' | 'NO_RESULT' | 'EXTERNAL_TIMEOUT';
export type Category = 'FOOD' | 'CAFE' | 'SIGHT' | 'CULTURE' | 'SHOP' | 'STAY' | 'ETC';
export type Choice = 'WANT' | 'NEUTRAL' | 'HARD';
export type HardReason = 'BUDGET' | 'DIET' | 'DISTANCE' | 'SCHEDULE' | 'PREFERENCE' | 'OTHER';
export type CandidateStatus = 'ACTIVE' | 'CONFIRMED';
export type Provider = 'KAKAO';

// 6장 공통 객체

export type UserRef = { user_id: string; nickname: string };

export type Member = UserRef & { role: Role; joined_at: string };

export type Invite = { token: string; url: string; expires_at: string };

export type Region = { code: string; name: string };

export type Trip = {
  trip_id: string;
  name: string;
  region_code: string | null;
  region_name: string;
  start_date: string | null;
  end_date: string | null;
  my_role: Role;
  members: Member[];
  candidate_count: number;
  confirmed_count: number;
  unresolved_count: number;
  created_at: string;
};

export type TripSummary = {
  trip_id: string;
  name: string;
  region_name: string;
  start_date: string | null;
  end_date: string | null;
  my_role: Role;
  member_count: number;
  candidate_count: number;
  unresolved_count: number;
  created_at: string;
};

export type Clue = { name: string; branch: string | null; region: string | null };

export type Share = {
  share_id: string;
  trip_id: string;
  status: ShareStatus;
  source_type: SourceType;
  source_url: string | null;
  shared_text: string | null;
  meta_title: string | null;
  clues: Clue[];
  fail_reason: FailReason | null;
  candidate_id: string | null;
  shared_by: UserRef;
  created_at: string;
  updated_at: string;
};

export type Place = {
  provider: Provider;
  provider_place_id: string;
  name: string;
  address: string | null;
  road_address: string | null;
  lat: number;
  lng: number;
  category_group_code: string | null;
  place_url: string | null;
};

/** 장소 검색 결과 하나. 저장하지 않는 임시 데이터다. */
export type PlaceSuggestion = Place & { category_hint: Category[] };

/** 해석(resolve), 재검색(search), 스크린샷 인식의 공통 응답. */
export type ResolveResult = {
  share_id: string;
  status: 'NEEDS_CONFIRMATION' | 'NEEDS_INPUT';
  source_type: SourceType;
  query: string | null;
  clues: Clue[];
  suggestions: PlaceSuggestion[];
  fail_reason: FailReason | null;
};

export type VoteCounts = {
  want: number;
  neutral: number;
  hard: number;
  voted: number;
  not_voted: number;
};

/** 요청한 사용자 본인의 의사. 다른 멤버의 개별 의사는 오지 않는다(D16). */
export type MyVote = {
  choice: Choice;
  hard_reason: HardReason | null;
  memo: string | null;
  updated_at: string;
};

export type CandidateSummary = {
  candidate_id: string;
  trip_id: string;
  status: CandidateStatus;
  place: Place;
  categories: Category[];
  reason: string | null;
  added_by: UserRef;
  source_count: number;
  votes: VoteCounts;
  my_vote: MyVote | null;
  confirmed_at: string | null;
  created_at: string;
};

export type CandidateSource = {
  share_id: string;
  source_type: SourceType;
  source_url: string | null;
  meta_title: string | null;
  shared_by: UserRef;
  created_at: string;
};

export type HardReasonCount = { reason: HardReason; count: number };

/** '어려워요' 메모. 작성자는 싣지 않는다(D16). */
export type HardMemo = { reason: HardReason; memo: string };

export type CandidateDetail = CandidateSummary & {
  sources: CandidateSource[];
  hard_reasons: HardReasonCount[];
  hard_memos: HardMemo[];
};

export type ResultItem = {
  candidate_id: string;
  name: string;
  categories: Category[];
  status: CandidateStatus;
  want: number;
  neutral: number;
  hard: number;
  voted: number;
  not_voted: number;
  hard_reasons: HardReasonCount[];
};

export type Results = {
  member_count: number;
  agreeable: ResultItem[];
  needs_discussion: ResultItem[];
  low_interest: ResultItem[];
};

export type DecidedCandidate = {
  candidate_id: string;
  name: string;
  categories: Category[];
  address: string | null;
  road_address: string | null;
  place_url: string | null;
  sources: { source_type: SourceType; source_url: string | null }[];
  confirmed_at: string;
};

/** 범주별 확정 목록. 후보는 첫 범주 묶음에만 나온다(D17). */
export type DecisionGroup = {
  groups: { category: Category; candidates: DecidedCandidate[] }[];
};

export type Comment = {
  comment_id: string;
  candidate_id: string;
  author: UserRef;
  body: string;
  created_at: string;
};

// 7장 요청·응답 본문

export type HealthStatus = { status: 'ok' };

export type DeviceRegistration = { user_id: string; device_token: string };

export type CreateTripRequest = {
  name: string;
  region_code?: string | null;
  region_name: string;
  start_date?: string | null;
  end_date?: string | null;
  /** 방장 닉네임(D13) */
  nickname: string;
};

export type CreateTripResponse = { trip: Trip; invite: Invite };

export type JoinTripRequest = { nickname: string };

export type CreateShareRequest = {
  /** 임시 보관함 항목마다 한 번 만든 UUID. 재전송에도 같은 값을 보낸다(D22). */
  client_request_id: string;
  url?: string | null;
  text?: string | null;
};

/** 기존 항목을 돌려주면 HTTP 200이고, 같은 링크의 재공유면 duplicate가 true다(D22). */
export type CreatedShare = Share & { duplicate: boolean };

export type ResolveMode = 'rule' | 'ai';

export type SearchRequest = { query: string };

export type ConfirmShareRequest = {
  provider: Provider;
  provider_place_id: string;
  /** 이 장소를 찾은 ResolveResult의 query */
  query: string;
  categories?: Category[] | null;
  reason?: string | null;
};

export type ConfirmShareResult = { candidate_id: string; merged: boolean; source_count: number };

export type CandidateListOptions = { category?: Category; sort?: 'votes' | 'created' };

/**
 * 후보 수정 본문. 생략하거나 undefined인 필드는 바꾸지 않고, reason: null은 추천 이유를 지운다(D24).
 * categories는 null로 지울 수 없다.
 */
export type CandidatePatch = { categories?: Category[]; reason?: string | null };

export type VoteRequest = {
  choice: Choice;
  /** choice가 HARD면 필수다. */
  hard_reason?: HardReason | null;
  /** choice가 HARD일 때만 값을 둔다. PUT이라 생략하면 지워진다. */
  memo?: string | null;
};

export type VoteResult = {
  candidate_id: string;
  choice: Choice;
  hard_reason: HardReason | null;
  memo: string | null;
  votes: VoteCounts;
};

/**
 * 기기에서 고른 이미지. 파일 이름이 있는 Blob이고 JPG·PNG 10MB 이하다.
 * 고른 이미지의 uri로 만든 expo-file-system의 File(`new File(uri)`)을 넘긴다. File은 이름·MIME 타입·바이트를 가진다.
 * expo/fetch는 React Native의 `{ uri, name, type }` 객체를 multipart로 보내지 못한다.
 */
export type ScreenshotImage = Blob & { name: string };

export type CreateCommentRequest = { body: string };
