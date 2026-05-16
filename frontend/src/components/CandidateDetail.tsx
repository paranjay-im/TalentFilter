import { CandidateResult } from '../types'
import { BarChart3, Target, TrendingUp, AlertTriangle, CheckCircle2, FileSearch } from 'lucide-react'

interface CandidateDetailProps {
  candidate: CandidateResult
}

export default function CandidateDetail({ candidate }: CandidateDetailProps) {
  const s3 = candidate.stage3_response
  if (!s3) return null

  const categories = [
    { key: 'core_skills', label: 'Core Skills' },
    { key: 'experience', label: 'Experience' },
    { key: 'impact', label: 'Impact' },
    { key: 'domain_fit', label: 'Domain Fit' },
    { key: 'education', label: 'Education' },
    { key: 'ats_communication', label: 'ATS Comm' },
  ]

  return (
    <div className="tf-details-panel" style={{ display: 'flex', flexDirection: 'column', gap: '2rem' }}>
      
      {/* Category Scores */}
      <div>
        <h4 style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '1rem', color: 'var(--text-main)' }}>
          <BarChart3 size={20} color="var(--primary)" /> Category Breakdown
        </h4>
        <div className="tf-grid-3">
          {categories.map((cat) => {
            const score = (s3.category_scores as any)[cat.key] as number || 0
            return (
              <div key={cat.key} className="tf-card" style={{ padding: '1rem' }}>
                <div style={{ fontSize: '0.875rem', color: 'var(--text-muted)' }}>{cat.label}</div>
                <div style={{ fontSize: '1.5rem', fontWeight: 700, color: 'var(--text-main)', marginTop: '0.25rem' }}>{score}<span style={{ fontSize: '0.875rem', color: 'var(--text-muted)'}}>/100</span></div>
                <div className="tf-score-bar">
                  <div className="tf-score-fill" style={{ width: `${score}%` }} />
                </div>
              </div>
            )
          })}
        </div>
      </div>

      {/* Skills Match */}
      <div className="tf-grid-3" style={{ gap: '1.5rem' }}>
        <div className="tf-card" style={{ borderLeft: '3px solid var(--success)' }}>
          <h5 style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', color: 'var(--success)', marginBottom: '0.75rem' }}>
            <CheckCircle2 size={16} /> Matched Skills
          </h5>
          <div>
            {s3.matched_skills.map((s) => (
              <span key={s} className="tf-tag matched">{s}</span>
            ))}
            {s3.matched_skills.length === 0 && <span style={{ fontSize: '0.875rem', color: 'var(--text-muted)' }}>No matched skills</span>}
          </div>
        </div>
        <div className="tf-card" style={{ borderLeft: '3px solid var(--danger)' }}>
          <h5 style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', color: 'var(--danger)', marginBottom: '0.75rem' }}>
            <AlertTriangle size={16} /> Missing Skills
          </h5>
          <div>
            {s3.missing_skills.map((s) => (
              <span key={s} className="tf-tag missing">{s}</span>
            ))}
            {s3.missing_skills.length === 0 && <span style={{ fontSize: '0.875rem', color: 'var(--text-muted)' }}>No missing skills</span>}
          </div>
        </div>
        <div className="tf-card" style={{ borderLeft: '3px solid var(--accent)' }}>
          <h5 style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', color: 'var(--accent)', marginBottom: '0.75rem' }}>
            <Target size={16} /> Nice-to-Have
          </h5>
          <div>
            {s3.nice_to_have_matched.map((s) => (
              <span key={s} className="tf-tag nice">{s}</span>
            ))}
            {s3.nice_to_have_matched.length === 0 && <span style={{ fontSize: '0.875rem', color: 'var(--text-muted)' }}>None</span>}
          </div>
        </div>
      </div>

      {/* Strengths and Gaps */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: '1.5rem' }}>
        <div className="tf-card">
          <h5 style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '1rem' }}>
            <TrendingUp size={16} color="var(--success)" /> Notable Strengths
          </h5>
          <ul style={{ paddingLeft: '1.25rem', fontSize: '0.875rem', color: 'var(--text-muted)', display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
            {s3.strengths.map((s, i) => <li key={i}>{s}</li>)}
            {s3.strengths.length === 0 && <li>No notable strengths identified</li>}
          </ul>
        </div>
        <div className="tf-card">
          <h5 style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '1rem' }}>
            <AlertTriangle size={16} color="var(--warning)" /> Identified Gaps
          </h5>
          <ul style={{ paddingLeft: '1.25rem', fontSize: '0.875rem', color: 'var(--text-muted)', display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
            {s3.gaps.map((s, i) => <li key={i}>{s}</li>)}
            {s3.gaps.length === 0 && <li>No significant gaps identified</li>}
          </ul>
        </div>
      </div>

      {/* Evidence */}
      <div className="tf-card">
        <h5 style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '1rem' }}>
          <FileSearch size={16} color="var(--primary)" /> Evidence Extracts
        </h5>
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
          {s3.evidence.map((e, i) => (
            <div key={i} style={{ borderLeft: '2px solid var(--surface-border)', paddingLeft: '1rem' }}>
              <div style={{ fontSize: '0.875rem', fontWeight: 600, color: 'var(--text-main)', marginBottom: '0.25rem' }}>{e.claim}</div>
              <div style={{ fontSize: '0.875rem', color: 'var(--text-muted)', fontStyle: 'italic' }}>"{e.resume_line}"</div>
            </div>
          ))}
          {s3.evidence.length === 0 && <div style={{ fontSize: '0.875rem', color: 'var(--text-muted)' }}>No direct evidence extracted.</div>}
        </div>
      </div>

      {/* Risk Flags */}
      {s3.risk_flags.length > 0 && (
        <div className="tf-card" style={{ background: 'var(--danger-light)', borderColor: 'var(--danger)' }}>
          <h5 style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', color: 'var(--danger)', marginBottom: '1rem' }}>
            <AlertTriangle size={16} /> Risk Flags
          </h5>
          <ul style={{ paddingLeft: '1.25rem', fontSize: '0.875rem', color: '#fca5a5', display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
            {s3.risk_flags.map((r, i) => <li key={i}>{r}</li>)}
          </ul>
        </div>
      )}
    </div>
  )
}
