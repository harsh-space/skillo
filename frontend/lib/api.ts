import { getApiBaseUrl } from './env';

const API_BASE = getApiBaseUrl();

export type ApiErrorCode =
  | 'NETWORK_UNAVAILABLE'
  | 'BACKEND_TIMEOUT'
  | 'REQUEST_CANCELLED'
  | 'NOT_FOUND'
  | 'CONFLICT'
  | 'GOAL_AMBIGUOUS'
  | 'GOAL_OUT_OF_SCOPE'
  | 'VALIDATION_ERROR'
  | 'SERVER_ERROR'
  | 'UNKNOWN_ERROR';

export class ApiError extends Error {
  public status: number;
  public code: ApiErrorCode;
  public details?: any;

  constructor(message: string, status: number = 0, code: ApiErrorCode = 'UNKNOWN_ERROR', details?: any) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

interface RequestOptions extends RequestInit {
  timeoutMs?: number;
}

async function request<T>(endpoint: string, options: RequestOptions = {}): Promise<T> {
  const { timeoutMs = 25000, signal: callerSignal, ...fetchOptions } = options;
  const controller = new AbortController();
  let timedOut = false;
  let callerCancelled = false;
  const onCallerAbort = () => {
    callerCancelled = true;
    controller.abort();
  };
  if (callerSignal) {
    if (callerSignal.aborted) {
      callerCancelled = true;
      controller.abort();
    } else {
      callerSignal.addEventListener('abort', onCallerAbort, { once: true });
    }
  }
  const timeoutId = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  const cleanEndpoint = endpoint.startsWith('/') ? endpoint : `/${endpoint}`;
  const url = `${API_BASE}${cleanEndpoint}`;

  try {
    const res = await fetch(url, {
      ...fetchOptions,
      headers: {
        'Content-Type': 'application/json',
        ...(fetchOptions.headers || {}),
      },
      signal: controller.signal,
    });

    if (!res.ok) {
      let errPayload: any = null;
      try {
        errPayload = await res.json();
      } catch {
        errPayload = null;
      }

      const rawDetail = errPayload?.detail;
      const detailObj = rawDetail && typeof rawDetail === 'object' ? rawDetail : null;
      const detailCode: string | undefined = detailObj?.code;
      const detailMsg: string | null =
        detailObj?.message ||
        (typeof rawDetail === 'string' ? rawDetail : null) ||
        (typeof errPayload === 'string' ? errPayload : null);

      if (res.status === 404) {
        throw new ApiError(detailMsg || 'Service endpoint not found (404).', 404, 'NOT_FOUND', errPayload);
      }
      if (res.status === 409) {
        const code: ApiErrorCode = detailCode === 'GOAL_AMBIGUOUS' ? 'GOAL_AMBIGUOUS' : 'CONFLICT';
        throw new ApiError(
          detailMsg || 'Goal matches multiple roles. Please choose one explicitly.',
          409,
          code,
          detailObj || errPayload
        );
      }
      if (res.status === 422) {
        const code: ApiErrorCode = detailCode === 'GOAL_OUT_OF_SCOPE' ? 'GOAL_OUT_OF_SCOPE' : 'VALIDATION_ERROR';
        throw new ApiError(
          detailMsg || 'Invalid request parameters.',
          422,
          code,
          detailObj || errPayload
        );
      }
      if (res.status >= 500) {
        throw new ApiError(detailMsg || 'Backend server encountered an error.', res.status, 'SERVER_ERROR', errPayload);
      }
      throw new ApiError(detailMsg || `Request failed with HTTP status ${res.status}.`, res.status, 'UNKNOWN_ERROR', errPayload);
    }

    const contentType = res.headers.get('content-type') || '';
    if (contentType.includes('application/json')) {
      return (await res.json()) as T;
    }
    return (await res.text()) as unknown as T;
  } catch (err: any) {
    if (err instanceof ApiError) throw err;
    if (err.name === 'AbortError') {
      if (callerCancelled && !timedOut) {
        throw new ApiError('Request was cancelled.', 0, 'REQUEST_CANCELLED');
      }
      throw new ApiError(
        'Backend server request timed out. The server may be warming up — please try again.',
        408,
        'BACKEND_TIMEOUT'
      );
    }
    throw new ApiError(
      'Unable to connect to the backend service. Please check your network connection.',
      0,
      'NETWORK_UNAVAILABLE'
    );
  } finally {
    clearTimeout(timeoutId);
    if (callerSignal) {
      callerSignal.removeEventListener('abort', onCallerAbort);
    }
  }
}

// ----------------------------------------------------------------------------
// Type Definitions (Stateless v3)
// ----------------------------------------------------------------------------

export interface Skill {
  skill_id: string;
  name: string;
  description: string;
}

export interface Role {
  role_id: string;
  name: string;
  description: string;
  required_skills: string[];
}

export interface CandidateRole {
  role_id: string;
  name: string;
  score: number;
}

export interface GoalParseResult {
  target_role: string | null;
  target_role_id: string | null;
  target_skills: string[];
  parsed_intent?: string;
  confidence?: number;
  is_ambiguous: boolean;
  status: 'matched' | 'ambiguous' | 'out_of_scope';
  candidate_roles: CandidateRole[];
  model_used?: string;
}

export interface ResourceInfo {
  resource_id: string;
  title: string;
  url: string | null;
  type: 'course' | 'project' | 'assessment';
  is_remedial: boolean;
  resource_status?: 'verified' | 'unavailable';
  difficulty?: 'beginner' | 'intermediate' | 'advanced';
  estimated_hours?: number;
}

export interface RoadmapStep {
  step_id: string;
  step: number;
  skill_id: string;
  skill_name: string;
  resource: ResourceInfo;
  type: string;
  status: 'not_started' | 'in_progress' | 'completed' | 'skippable';
  explanation: string;
  is_remedial: boolean;
  prerequisites: string[];
  gap_score: number;
  difficulty_stage?: 'foundations' | 'core' | 'advanced' | 'remedial';
  estimated_hours?: number;
}

export interface GapSkillDetail {
  skill_id: string;
  name: string;
  similarity_score: number;
  status: 'missing' | 'partial' | 'matched';
  closest_matched_skill?: string;
  match_tier?: string;
  is_partial_match?: boolean;
}

export interface GapSummary {
  missing_skills: string[];
  matched_skills: string[];
  partial_skills?: string[];
  details: GapSkillDetail[];
}

export interface RoadmapData {
  target_role: string;
  target_role_id: string;
  roadmap: RoadmapStep[];
  gap_summary: GapSummary;
  total_estimated_hours?: number;
  model_backend?: string;
  taxonomy_version?: string;
  pipeline_version?: string;
  updated_at: string;
}

export interface FeedbackResult {
  message: string;
  adaptation_applied: string;
  updated_roadmap: RoadmapStep[];
  newly_mastered_skill?: string | null;
}

// ----------------------------------------------------------------------------
// Stateless API Endpoints
// ----------------------------------------------------------------------------

export async function fetchTaxonomy() {
  return request<{ skills: Skill[]; roles: Role[]; prerequisites: any[] }>('/taxonomy');
}

export async function parseGoal(goal_text: string): Promise<GoalParseResult> {
  return request<GoalParseResult>('/goal', {
    method: 'POST',
    body: JSON.stringify({ goal_text }),
  });
}

export async function generateRoadmap(params: {
  target_role_id?: string;
  goal_text?: string;
  current_skills: string[];
  preferred_type?: string;
}): Promise<RoadmapData> {
  return request<RoadmapData>('/recommend', {
    method: 'POST',
    body: JSON.stringify(params),
  });
}

export async function sendFeedback(
  steps: RoadmapStep[],
  step_id: string,
  event: string,
  value?: number
): Promise<FeedbackResult> {
  return request<FeedbackResult>('/feedback', {
    method: 'POST',
    body: JSON.stringify({ steps, step_id, event, value }),
  });
}

export async function getStepExplanation(
  step: RoadmapStep,
  target_role: string,
  all_steps: RoadmapStep[]
) {
  return request<any>('/explain', {
    method: 'POST',
    body: JSON.stringify({ step, target_role, all_steps }),
  });
}
