import { JobSessionSummary, JobStatus, SSEEvent } from './types'

const API_BASE = '/api'
const API_KEY = 'dev-api-key-change-me'

async function fetchWithKey(url: string, options: RequestInit = {}) {
  const res = await fetch(url, {
    ...options,
    headers: {
      ...options.headers,
      'X-API-Key': API_KEY,
    },
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res
}

export async function createJob(): Promise<{ job_id: string; status: string; created_at: string }> {
  const res = await fetchWithKey(`${API_BASE}/jobs`, { method: 'POST' })
  return res.json()
}

export async function listJobs(): Promise<JobSessionSummary[]> {
  const res = await fetchWithKey(`${API_BASE}/jobs`)
  return res.json()
}

export async function uploadJD(jobId: string, file: File): Promise<any> {
  const form = new FormData()
  form.append('file', file)
  const res = await fetchWithKey(`${API_BASE}/jobs/${jobId}/jd`, {
    method: 'POST',
    body: form,
  })
  return res.json()
}

export async function uploadResumes(jobId: string, files: File[]): Promise<any> {
  const form = new FormData()
  files.forEach((f) => form.append('files', f))
  const res = await fetchWithKey(`${API_BASE}/jobs/${jobId}/resumes`, {
    method: 'POST',
    body: form,
  })
  return res.json()
}

export async function startScreening(jobId: string): Promise<any> {
  const res = await fetchWithKey(`${API_BASE}/jobs/${jobId}/start`, { method: 'POST' })
  return res.json()
}

export async function getJobStatus(jobId: string): Promise<JobStatus> {
  const res = await fetchWithKey(`${API_BASE}/jobs/${jobId}`)
  return res.json()
}

export function connectSSE(jobId: string, onMessage: (event: SSEEvent) => void, onError?: (err: Event) => void) {
  const evtSource = new EventSource(`${API_BASE}/jobs/${jobId}/events?api_key=${encodeURIComponent(API_KEY)}`, {
    withCredentials: false,
  })

  evtSource.onmessage = (e) => {
    try {
      const parsed: SSEEvent = JSON.parse(e.data)
      onMessage(parsed)
    } catch {
      // ignore malformed
    }
  }

  evtSource.onerror = (e) => {
    onError?.(e)
  }

  return () => {
    evtSource.close()
  }
}
