export interface Stage1Response {
  role_title: string | null
  seniority: string | null
  domain: string | null
  must_have_skills: string[]
  nice_to_have_skills: string[]
  years_experience_min: number | null
  years_experience_max: number | null
  key_responsibilities: string[]
  important_keywords: string[]
  location_requirement: string | null
  team_context: string | null
}

export interface CategoryScores {
  core_skills: number
  experience: number
  impact: number
  domain_fit: number
  education: number
  ats_communication: number
}

export interface EvidenceEntry {
  claim: string
  resume_line: string
}

export interface Stage3Response {
  candidate_name: string
  overall_score: number
  recommendation: string
  category_scores: CategoryScores
  raw_score_before_penalties: number
  penalties_applied: number
  matched_skills: string[]
  missing_skills: string[]
  nice_to_have_matched: string[]
  strengths: string[]
  gaps: string[]
  risk_flags: string[]
  evidence: EvidenceEntry[]
  one_line_summary: string
}

export interface CandidateResult {
  candidate_id: string
  filename: string
  status: string
  overall_score: number | null
  recommendation: string | null
  one_line_summary: string | null
  stage3_response: Stage3Response | null
  error_message: string | null
}

export interface StagePayload {
  label: string
  body: unknown
}

export interface PipelineStageEvent {
  scope: 'job' | 'candidate'
  stage: string
  status: 'started' | 'completed' | 'failed'
  candidate_id?: string | null
  filename?: string | null
  started_at?: string | null
  completed_at?: string | null
  request?: StagePayload | null
  response?: StagePayload | null
  error_message?: string | null
}

export interface JobStatus {
  job_id: string
  status: string
  jd_filename: string | null
  rubric_preset: string | null
  jd_object: Stage1Response | null
  created_at: string
  updated_at: string
  error_message: string | null
  candidates: CandidateResult[]
  pipeline_events: PipelineStageEvent[]
}

export interface JobSessionSummary {
  job_id: string
  status: string
  jd_filename: string | null
  created_at: string
  updated_at: string
  candidate_count: number
  scored_count: number
  failed_count: number
}

export interface SSEEvent {
  event: string
  data: Record<string, any>
}
