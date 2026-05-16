import React, { useCallback, useEffect, useRef, useState } from 'react'
import {
  Activity,
  AlertCircle,
  ArchiveRestore,
  Briefcase,
  CheckCircle2,
  ChevronRight,
  Download,
  FileSearch,
  Loader2,
  Play,
  RefreshCw,
  SearchCheck,
  Users,
} from 'lucide-react'
import UploadZone from './components/UploadZone'
import Leaderboard from './components/Leaderboard'
import { connectSSE, createJob, getJobStatus, listJobs, startScreening, uploadJD, uploadResumes } from './api'
import { JobSessionSummary, JobStatus, PipelineStageEvent, SSEEvent } from './types'

type UploadProcessingState = 'idle' | 'uploading' | 'processing' | 'ready'

const stageMeta: Record<string, { label: string; description: string }> = {
  stage0: {
    label: 'Document Extraction',
    description: 'Reads the uploaded file and converts it into plain text for the pipeline.',
  },
  stage0_5: {
    label: 'PII Redaction',
    description: 'Masks personal details before the resume is analyzed further.',
  },
  stage1: {
    label: 'JD Normalization',
    description: 'Turns the job description into structured hiring criteria and rubric inputs.',
  },
  stage2: {
    label: 'Resume Structuring',
    description: 'Extracts candidate experience, skills, education, and achievements into a consistent format.',
  },
  stage3: {
    label: 'Rubric Evaluation',
    description: 'Scores the candidate against the job requirements and generates the recommendation.',
  },
}

function formatBody(body: unknown) {
  if (typeof body === 'string') {
    return body
  }
  return JSON.stringify(body, null, 2)
}

function getResumeLabel(event: PipelineStageEvent) {
  if (event.scope !== 'candidate') {
    return 'Job description'
  }

  const filename = event.filename || 'Resume'
  const extensionIndex = filename.lastIndexOf('.')
  const baseName = extensionIndex > 0 ? filename.slice(0, extensionIndex) : filename
  return baseName
}

function summarizePipelineEvent(event: PipelineStageEvent) {
  const stageLabel = stageMeta[event.stage]?.label || event.stage
  const owner = event.scope === 'candidate' ? (event.filename || event.candidate_id || 'candidate') : 'job description'
  if (event.status === 'started') {
    return `${stageLabel} started for ${owner}`
  }
  if (event.status === 'failed') {
    return `${stageLabel} failed for ${owner}`
  }
  return `${stageLabel} completed for ${owner}`
}

export default function App() {
  const [sessions, setSessions] = useState<JobSessionSummary[]>([])
  const [jobId, setJobId] = useState<string | null>(null)
  const [jdFile, setJdFile] = useState<File | null>(null)
  const [resumeFiles, setResumeFiles] = useState<File[]>([])
  const [jobStatus, setJobStatus] = useState<JobStatus | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [currentStep, setCurrentStep] = useState(1)
  const [jdUploadState, setJdUploadState] = useState<UploadProcessingState>('idle')
  const [resumeUploadState, setResumeUploadState] = useState<UploadProcessingState>('idle')
  const [pipelineEvents, setPipelineEvents] = useState<PipelineStageEvent[]>([])
  const [activePipelineEvent, setActivePipelineEvent] = useState<PipelineStageEvent | null>(null)
  const [activeEvaluationCandidateIds, setActiveEvaluationCandidateIds] = useState<string[]>([])
  const sseDisconnectRef = useRef<(() => void) | null>(null)

  const loadSessions = useCallback(async () => {
    const items = await listJobs()
    setSessions(items)
    return items
  }, [])

  const refreshJobStatus = useCallback(async (id: string, options?: { preserveStep?: boolean }) => {
    const status = await getJobStatus(id)
    setJobStatus(status)
    setPipelineEvents(status.pipeline_events || [])
    setActivePipelineEvent((current) => current ?? status.pipeline_events?.[0] ?? null)

    if (status.jd_object) {
      setJdUploadState('ready')
    } else if (status.jd_filename && jdUploadState !== 'uploading') {
      setJdUploadState('processing')
    }

    if (status.candidates.length > 0 && resumeUploadState !== 'uploading') {
      setResumeUploadState('ready')
    }

    if (!options?.preserveStep && status.status === 'processing') {
      setCurrentStep(3)
    }

    await loadSessions()

    return status
  }, [jdUploadState, loadSessions, resumeUploadState])

  const handlePipelineEvent = useCallback((event: PipelineStageEvent) => {
    setActivePipelineEvent(event)
    setPipelineEvents((prev) => [event, ...prev].slice(0, 24))
  }, [])

  const connectEventSource = useCallback((id: string) => {
    if (sseDisconnectRef.current) {
      sseDisconnectRef.current()
    }

    const disconnect = connectSSE(
      id,
      (evt: SSEEvent) => {
        if (evt.event === 'pipeline.stage') {
          handlePipelineEvent(evt.data as PipelineStageEvent)
          return
        }

        if (evt.event === 'jd.normalized') {
          setJdUploadState('ready')
          refreshJobStatus(id).catch(() => undefined)
          return
        }

        if (evt.event === 'resume.processing') {
          refreshJobStatus(id).catch(() => undefined)
          return
        }

        if (evt.event === 'resume.scored') {
          refreshJobStatus(id).catch(() => undefined)
          return
        }

        if (evt.event === 'job.completed') {
          setCurrentStep(4)
          refreshJobStatus(id, { preserveStep: true }).catch(() => undefined)
          return
        }

        if (evt.event === 'error') {
          setError(evt.data.message || 'An error occurred')
          refreshJobStatus(id).catch(() => undefined)
        }
      },
      () => {
        setTimeout(() => connectEventSource(id), 3000)
      }
    )

    sseDisconnectRef.current = disconnect
  }, [handlePipelineEvent, refreshJobStatus])

  useEffect(() => {
    loadSessions().catch(() => undefined)
  }, [loadSessions])

  useEffect(() => {
    if (!jobId) {
      return
    }
    connectEventSource(jobId)
    refreshJobStatus(jobId).catch(() => undefined)
  }, [connectEventSource, jobId, refreshJobStatus])

  useEffect(() => {
    if (!jobId) {
      return
    }

    if (currentStep !== 2 && currentStep !== 3) {
      return
    }

    const interval = window.setInterval(() => {
      refreshJobStatus(jobId).catch(() => undefined)
    }, 2500)

    return () => window.clearInterval(interval)
  }, [currentStep, jobId, refreshJobStatus])

  useEffect(() => {
    return () => {
      if (sseDisconnectRef.current) {
        sseDisconnectRef.current()
      }
    }
  }, [])

  const handleCreateJob = async () => {
    try {
      setLoading(true)
      setError(null)
      const job = await createJob()
      setJobId(job.job_id)
      setJobStatus(null)
      setJdFile(null)
      setResumeFiles([])
      setPipelineEvents([])
      setActivePipelineEvent(null)
      setActiveEvaluationCandidateIds([])
      setJdUploadState('idle')
      setResumeUploadState('idle')
      setCurrentStep(2)
      await loadSessions()
    } catch (e: any) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }

  const handleUploadJD = async (files: File[]) => {
    if (!jobId || files.length === 0) return

    try {
      setLoading(true)
      setError(null)
      setJdFile(files[0])
      setJdUploadState('uploading')
      await uploadJD(jobId, files[0])
      setJdUploadState('processing')
      await refreshJobStatus(jobId)
    } catch (e: any) {
      setError(e.message)
      setJdUploadState('idle')
    } finally {
      setLoading(false)
    }
  }

  const handleUploadResumes = async (files: File[]) => {
    if (!jobId || files.length === 0) return

    try {
      setLoading(true)
      setError(null)
      setResumeUploadState('uploading')
      await uploadResumes(jobId, files)
      setResumeFiles((prev) => [...prev, ...files])
      setResumeUploadState('ready')
      await refreshJobStatus(jobId)
    } catch (e: any) {
      setError(e.message)
      setResumeUploadState('idle')
    } finally {
      setLoading(false)
    }
  }

  const handleStart = async () => {
    if (!jobId) return

    try {
      setLoading(true)
      setError(null)
      const latestStatus = await refreshJobStatus(jobId, { preserveStep: true })
      const pendingCandidateIds = latestStatus.candidates
        .filter((candidate) => candidate.status === 'pending')
        .map((candidate) => candidate.candidate_id)

      if (pendingCandidateIds.length === 0) {
        setError('No new resumes are pending evaluation.')
        return
      }

      setCurrentStep(3)
      setPipelineEvents([])
      setActivePipelineEvent(null)
      setActiveEvaluationCandidateIds(pendingCandidateIds)
      await startScreening(jobId)
      await refreshJobStatus(jobId)
    } catch (e: any) {
      setError(e.message)
      setCurrentStep(2)
      await refreshJobStatus(jobId).catch(() => undefined)
    } finally {
      setLoading(false)
    }
  }

  const handleRefresh = async () => {
    if (!jobId) return
    try {
      await refreshJobStatus(jobId, { preserveStep: true })
    } catch (e: any) {
      setError(e.message)
    }
  }

  const handleExportCSV = () => {
    if (!jobStatus) return
    const rows = jobStatus.candidates.map((c, idx) => ({
      Rank: idx + 1,
      Name: c.stage3_response?.candidate_name || c.filename,
      Filename: c.filename,
      Score: c.overall_score ?? '',
      Recommendation: c.recommendation ?? '',
      Summary: c.one_line_summary ?? '',
      Status: c.status,
    }))
    if (!rows.length) return
    const headers = Object.keys(rows[0])
    const csv = [headers.join(','), ...rows.map((r) => headers.map((h) => `"${(r as any)[h]}"`).join(','))].join('\n')
    const blob = new Blob([csv], { type: 'text/csv' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `results-${jobId}.csv`
    a.click()
    URL.revokeObjectURL(url)
  }

  const handleOpenSession = async (sessionId: string) => {
    try {
      setLoading(true)
      setError(null)
      setJobId(sessionId)
      setJdFile(null)
      setResumeFiles([])
      setActiveEvaluationCandidateIds([])
      const status = await getJobStatus(sessionId)
      setJobStatus(status)
      setPipelineEvents(status.pipeline_events || [])
      setActivePipelineEvent(status.pipeline_events?.[0] ?? null)
      setJdUploadState(status.jd_object ? 'ready' : status.jd_filename ? 'processing' : 'idle')
      setResumeUploadState(status.candidates.length > 0 ? 'ready' : 'idle')
      if (status.status === 'completed' || status.status === 'partial_failed') {
        setCurrentStep(4)
      } else if (status.status === 'processing') {
        setCurrentStep(3)
      } else {
        setCurrentStep(2)
      }
    } catch (e: any) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }

  const jdReady = Boolean(jobStatus?.jd_object)
  const resumeCount = jobStatus?.candidates.length ?? resumeFiles.length
  const resumesReady = resumeCount > 0 && resumeUploadState === 'ready'
  const uploadsReady = Boolean(jobId && jdReady && resumesReady && jdUploadState === 'ready')
  const pendingCandidates = jobStatus?.candidates.filter((candidate) => candidate.status === 'pending') || []
  const pendingResumeCount = pendingCandidates.length
  const canStart = uploadsReady && !loading && jobStatus?.status !== 'processing' && pendingResumeCount > 0
  const evaluationCandidates = activeEvaluationCandidateIds.length > 0
    ? (jobStatus?.candidates.filter((candidate) => activeEvaluationCandidateIds.includes(candidate.candidate_id)) || [])
    : (jobStatus?.candidates || [])
  const scoredCandidates = evaluationCandidates.filter((candidate) => candidate.status === 'scored').length
  const failedCandidates = evaluationCandidates.filter((candidate) => candidate.status === 'failed').length
  const evaluationBatchSize = activeEvaluationCandidateIds.length > 0 ? activeEvaluationCandidateIds.length : evaluationCandidates.length
  const progressPercent = evaluationBatchSize > 0 ? ((scoredCandidates + failedCandidates) / evaluationBatchSize) * 100 : 0
  const evaluationFinished = jobStatus?.status === 'completed' || jobStatus?.status === 'partial_failed'
  const evaluationFailed = jobStatus?.status === 'partial_failed'
  const evaluationHeadline = evaluationFinished
    ? evaluationFailed
      ? 'Evaluation finished with some candidate failures'
      : 'Evaluation finished successfully'
    : activePipelineEvent
      ? summarizePipelineEvent(activePipelineEvent)
      : 'Multi-stage AI analysis running...'
  const evaluationSubheadline = evaluationFinished
    ? `Reviewed ${evaluationBatchSize || resumeCount} candidate${(evaluationBatchSize || resumeCount) === 1 ? '' : 's'}${failedCandidates > 0 ? ` with ${failedCandidates} failure${failedCandidates === 1 ? '' : 's'}` : ''}.`
    : `Processed ${scoredCandidates + failedCandidates} of ${evaluationBatchSize} new candidate${evaluationBatchSize === 1 ? '' : 's'}`
  const showUploadUnlockNote =
    Boolean(jobId) &&
    !uploadsReady &&
    (
      jdUploadState === 'uploading' ||
      jdUploadState === 'processing' ||
      resumeUploadState === 'uploading' ||
      Boolean(jdFile) ||
      resumeCount > 0
    )

  const canOpenStep = (step: number) => {
    if (step === 1) return true
    if (step === 2) return Boolean(jobId)
    if (step === 3) return Boolean(jobId && (jobStatus?.status === 'processing' || jobStatus?.status === 'completed' || jobStatus?.status === 'partial_failed'))
    if (step === 4) return Boolean(jobStatus?.status === 'completed' || jobStatus?.status === 'partial_failed')
    return false
  }

  const handleStepNavigation = (step: number) => {
    if (!canOpenStep(step)) return
    setCurrentStep(step)
  }

  const uploadChecklist = [
    {
      label: 'Job description parsed',
      complete: jdReady,
      pending: jdUploadState === 'uploading' || jdUploadState === 'processing',
    },
    {
      label: 'Candidate resumes uploaded',
      complete: resumesReady,
      pending: resumeUploadState === 'uploading',
    },
  ]
  const displayedJdFiles = jdFile
    ? [{ name: jdFile.name, size: jdFile.size }]
    : jobStatus?.jd_filename
      ? [{ name: jobStatus.jd_filename }]
      : []
  const displayedResumeFiles = resumeFiles.length > 0
    ? resumeFiles.map((file) => ({ name: file.name, size: file.size }))
    : (jobStatus?.candidates || []).map((candidate) => ({ name: candidate.filename }))

  return (
    <div className="tf-app">
      <header className="tf-header">
        <div className="tf-header-logo">
          <Activity size={28} />
          TalentFilter
        </div>
        <div className="tf-header-subtitle">AI-Powered Recruitment Intelligence</div>
      </header>

      <main className="tf-main">
        {error && (
          <div className="tf-error">
            <AlertCircle size={20} />
            <span style={{ fontWeight: 600 }}>System Error:</span> {error}
          </div>
        )}

        <div className="tf-stepper">
          {[
            { num: 1, label: 'Create Job' },
            { num: 2, label: 'Upload Data' },
            { num: 3, label: 'AI Evaluation' },
            { num: 4, label: 'Results' },
          ].map((step, idx) => (
            <React.Fragment key={step.num}>
              <button
                type="button"
                onClick={() => handleStepNavigation(step.num)}
                disabled={!canOpenStep(step.num)}
                className={`tf-step tf-step-button ${currentStep === step.num ? 'active' : ''} ${currentStep > step.num ? 'completed' : ''} ${canOpenStep(step.num) ? 'clickable' : ''}`}
              >
                <div className="tf-step-icon">
                  {currentStep > step.num ? <CheckCircle2 size={16} /> : step.num}
                </div>
                <span>{step.label}</span>
              </button>
              {idx < 3 && <div className="tf-step-line" />}
            </React.Fragment>
          ))}
        </div>

        {currentStep === 1 && (
          <div className="tf-session-grid">
            <div className="tf-card" style={{ textAlign: 'center', padding: '5rem 2rem' }}>
              <h2 className="tf-title">Start a New Screening</h2>
              <p className="tf-subtitle">Deploy state-of-the-art AI to evaluate candidate resumes against your specific job requirements with deep semantic understanding.</p>
              <button
                onClick={handleCreateJob}
                disabled={loading}
                className="tf-btn tf-btn-primary"
                style={{ padding: '1rem 2rem', fontSize: '1rem' }}
              >
                {loading ? <Loader2 size={20} className="tf-spinner" /> : <Play size={20} />}
                Initialize Workspace
              </button>
            </div>

            <div className="tf-card">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
                <h3 className="tf-section-title" style={{ margin: 0 }}>
                  <ArchiveRestore size={20} color="var(--accent)" /> Recent Sessions
                </h3>
                <button onClick={() => loadSessions().catch(() => undefined)} className="tf-btn tf-btn-secondary">
                  <RefreshCw size={16} /> Refresh
                </button>
              </div>

              <div className="tf-session-list">
                {sessions.length === 0 && (
                  <div className="tf-stage-empty" style={{ minHeight: '220px' }}>
                    No saved sessions yet. Once you run a screening, it will appear here for instant reopen.
                  </div>
                )}

                {sessions.map((session) => (
                  <button
                    key={session.job_id}
                    type="button"
                    className="tf-session-item"
                    onClick={() => handleOpenSession(session.job_id)}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', gap: '1rem', alignItems: 'flex-start' }}>
                      <div>
                        <div className="tf-session-title">{session.jd_filename || 'Untitled screening session'}</div>
                        <div className="tf-session-meta">Session ID: {session.job_id}</div>
                      </div>
                      <span className={`tf-stage-badge ${session.status === 'failed' ? 'failed' : session.status === 'processing' ? 'started' : 'completed'}`}>
                        {session.status}
                      </span>
                    </div>
                    <div className="tf-session-stats">
                      <span><SearchCheck size={14} /> {session.candidate_count} resumes</span>
                      <span><CheckCircle2 size={14} /> {session.scored_count} scored</span>
                      {session.failed_count > 0 && <span><AlertCircle size={14} /> {session.failed_count} failed</span>}
                    </div>
                  </button>
                ))}
              </div>
            </div>
          </div>
        )}

        {currentStep === 2 && jobId && (
          <div className="tf-card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '2rem' }}>
              <h3 className="tf-section-title" style={{ margin: 0 }}>
                <Briefcase size={20} color="var(--primary)" /> Workspace Data
              </h3>
              <div style={{ fontSize: '0.875rem', color: 'var(--text-muted)' }}>
                Session ID: <span style={{ fontFamily: 'monospace', color: 'var(--accent)' }}>{jobId}</span>
              </div>
            </div>

            <div className="tf-upload-grid">
              <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
                <div style={{ fontWeight: 600, color: 'var(--text-main)', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                  <Briefcase size={16} color="var(--accent)" /> Job Description
                </div>
                <UploadZone
                  label="Upload JD Document"
                  accept=".pdf,.docx,.doc,.txt"
                  onFilesSelected={handleUploadJD}
                  disabled={loading || jobStatus?.status === 'processing'}
                  files={displayedJdFiles}
                  processingLabel={
                    jdUploadState === 'uploading'
                      ? 'Uploading job description...'
                      : jdUploadState === 'processing'
                        ? 'Processing job description with AI...'
                        : null
                  }
                />
                {jobStatus?.jd_object && (
                  <div style={{ background: 'var(--primary-light)', border: '1px solid var(--primary)', borderRadius: '0.5rem', padding: '1rem', marginTop: '1rem' }}>
                    <div style={{ fontSize: '0.75rem', color: 'var(--primary)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: '0.25rem', fontWeight: 600 }}>Detected Role</div>
                    <div style={{ fontWeight: 600, color: 'var(--text-main)' }}>{jobStatus.jd_object.role_title}</div>
                    <div style={{ fontSize: '0.875rem', color: 'var(--text-muted)', marginTop: '0.5rem' }}>
                      Seniority: <span style={{ color: 'var(--text-main)' }}>{jobStatus.jd_object.seniority}</span> • Domain: <span style={{ color: 'var(--text-main)' }}>{jobStatus.jd_object.domain}</span>
                    </div>
                  </div>
                )}
              </div>

              <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
                <div style={{ fontWeight: 600, color: 'var(--text-main)', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                  <Users size={16} color="var(--accent)" /> Candidate Resumes ({resumeCount})
                </div>
                <UploadZone
                  label="Upload Candidate Resumes"
                  accept=".pdf,.docx,.doc,.txt"
                  multiple
                  onFilesSelected={handleUploadResumes}
                  disabled={loading || jobStatus?.status === 'processing'}
                  files={displayedResumeFiles}
                  processingLabel={resumeUploadState === 'uploading' ? 'Uploading resumes and registering candidates...' : null}
                />
              </div>
            </div>

            <div className="tf-status-strip">
              {uploadChecklist.map((item) => (
                <div key={item.label} className={`tf-status-pill ${item.complete ? 'ready' : item.pending ? 'pending' : 'idle'}`}>
                  {item.complete ? <CheckCircle2 size={14} /> : item.pending ? <Loader2 size={14} className="tf-spinner" /> : <FileSearch size={14} />}
                  <span>{item.label}</span>
                </div>
              ))}
            </div>

            {showUploadUnlockNote && (
              <div className="tf-inline-note">
                <Loader2 size={16} className="tf-spinner" />
                <span>AI Evaluation will unlock after the JD has finished processing and at least one resume has been uploaded.</span>
              </div>
            )}

            <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: '3rem', paddingTop: '2rem', borderTop: '1px solid var(--surface-border)' }}>
              <button
                onClick={handleStart}
                disabled={!canStart}
                className="tf-btn tf-btn-success"
              >
                {loading && currentStep === 2 ? <Loader2 size={16} className="tf-spinner" /> : <Play size={16} />}
                {jobStatus?.candidates?.some((candidate) => candidate.status === 'scored' || candidate.status === 'failed')
                  ? 'Evaluate New Resumes'
                  : 'Start AI Evaluation'} <ChevronRight size={16} />
              </button>
            </div>
          </div>
        )}

        {currentStep === 3 && (
          <div className="tf-evaluation-layout">
            <div className="tf-card" style={{ width: '100%' }}>
              <h3 className="tf-section-title" style={{ justifyContent: 'center', marginBottom: '2rem' }}>
                          <Activity size={24} color="var(--primary)" /> Evaluation Pipeline Active
              </h3>
              <div className="tf-progress-card">
                {evaluationFinished ? (
                  <CheckCircle2 size={32} color="var(--success)" />
                ) : (
                  <Loader2 size={32} color="var(--primary)" className="tf-spinner" />
                )}
                <div style={{ flexGrow: 1 }}>
                  <div style={{ fontWeight: 600, fontSize: '1.125rem', marginBottom: '0.25rem' }}>
                    {evaluationHeadline}
                  </div>
                  <div style={{ fontSize: '0.875rem', color: 'var(--text-muted)' }}>
                    {evaluationSubheadline}
                  </div>
                  <div style={{ marginTop: '1rem', background: 'var(--surface-border)', height: '8px', borderRadius: '4px', overflow: 'hidden' }}>
                    <div
                      style={{
                        height: '100%',
                        background: 'var(--primary)',
                        width: `${progressPercent}%`,
                        transition: 'width 0.5s ease',
                      }}
                    />
                  </div>
                </div>
              </div>

              <div className="tf-stage-grid">
                <div className="tf-stage-column">
                  <div className="tf-stage-panel-title">Pipeline feed</div>
                  <div className="tf-stage-list">
                    {pipelineEvents.length === 0 && (
                      <div className="tf-stage-empty">Waiting for live pipeline updates...</div>
                    )}
                    {pipelineEvents.map((event, index) => (
                      <button
                        key={`${event.scope}-${event.candidate_id || 'job'}-${event.stage}-${event.status}-${index}`}
                        type="button"
                        className={`tf-stage-item ${activePipelineEvent === event ? 'active' : ''}`}
                        onClick={() => setActivePipelineEvent(event)}
                      >
                        <div style={{ display: 'flex', justifyContent: 'space-between', gap: '1rem' }}>
                          <span>{stageMeta[event.stage]?.label || event.stage}</span>
                          <span className={`tf-stage-badge ${event.status}`}>{event.status}</span>
                        </div>
                        <div className="tf-stage-item-owner-row">
                          <span className={`tf-stage-owner-pill ${event.scope === 'candidate' ? 'candidate' : 'job'}`}>
                            {event.scope === 'candidate' ? 'Resume' : 'JD'}
                          </span>
                          <span className="tf-stage-owner-name">{getResumeLabel(event)}</span>
                        </div>
                        <div className="tf-stage-item-description">
                          {stageMeta[event.stage]?.description || 'Pipeline activity update.'}
                        </div>
                        <div className="tf-stage-item-meta">
                          {event.scope === 'candidate'
                            ? (event.filename || event.candidate_id)
                            : 'Shared job requirements context'}
                        </div>
                      </button>
                    ))}
                  </div>
                </div>

                <div className="tf-stage-column">
                  <div className="tf-stage-panel-title">Stage payloads</div>
                  {activePipelineEvent ? (
                    <div className="tf-stage-details">
                      <div className="tf-stage-details-header">
                        <div>
                          <div style={{ fontWeight: 600 }}>{stageMeta[activePipelineEvent.stage]?.label || activePipelineEvent.stage}</div>
                          <div className="tf-stage-details-owner">
                            <span className={`tf-stage-owner-pill ${activePipelineEvent.scope === 'candidate' ? 'candidate' : 'job'}`}>
                              {activePipelineEvent.scope === 'candidate' ? 'Resume' : 'JD'}
                            </span>
                            <span>
                              {activePipelineEvent.scope === 'candidate'
                                ? getResumeLabel(activePipelineEvent)
                                : 'Job description'}
                            </span>
                          </div>
                        </div>
                        <span className={`tf-stage-badge ${activePipelineEvent.status}`}>{activePipelineEvent.status}</span>
                      </div>

                      <div className="tf-stage-summary">
                        {stageMeta[activePipelineEvent.stage]?.description || 'Pipeline activity update.'}
                      </div>

                      {activePipelineEvent.request && (
                        <div className="tf-payload-block">
                          <div className="tf-payload-label">{activePipelineEvent.request.label}</div>
                          <pre>{formatBody(activePipelineEvent.request.body)}</pre>
                        </div>
                      )}

                      {activePipelineEvent.response && (
                        <div className="tf-payload-block">
                          <div className="tf-payload-label">{activePipelineEvent.response.label}</div>
                          <pre>{formatBody(activePipelineEvent.response.body)}</pre>
                        </div>
                      )}

                      {activePipelineEvent.error_message && (
                        <div className="tf-inline-note tf-inline-note-danger">
                          <AlertCircle size={16} />
                          <span>{activePipelineEvent.error_message}</span>
                        </div>
                      )}
                    </div>
                  ) : (
                    <div className="tf-stage-empty">Select a pipeline event to inspect its request and response bodies.</div>
                  )}
                </div>
              </div>

              <div style={{ textAlign: 'center', marginTop: '2rem' }}>
                <button onClick={handleRefresh} className="tf-btn tf-btn-secondary">
                  <RefreshCw size={16} /> Sync Status
                </button>
              </div>
            </div>
          </div>
        )}

        {currentStep === 4 && (
          <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.5rem' }}>
              <h2 className="tf-title" style={{ margin: 0, fontSize: '1.75rem' }}>Final Recommendations</h2>
              <div style={{ display: 'flex', gap: '1rem' }}>
                <button onClick={handleRefresh} className="tf-btn tf-btn-secondary">
                  <RefreshCw size={16} /> Refresh
                </button>
                <button onClick={handleExportCSV} className="tf-btn tf-btn-primary">
                  <Download size={16} /> Export Data
                </button>
              </div>
            </div>

            <Leaderboard candidates={jobStatus?.candidates || []} />
          </div>
        )}
      </main>
    </div>
  )
}
