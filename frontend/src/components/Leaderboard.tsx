import React, { useState } from 'react'
import { ChevronDown, ChevronUp, Award, AlertTriangle, CheckCircle, XCircle, MinusCircle } from 'lucide-react'
import { CandidateResult } from '../types'
import CandidateDetail from './CandidateDetail'

interface LeaderboardProps {
  candidates: CandidateResult[]
}

function getRecommendationIcon(rec: string | null) {
  if (!rec) return <MinusCircle size={16} />
  if (rec === 'Strong match') return <CheckCircle size={16} />
  if (rec === 'Potential match') return <Award size={16} />
  if (rec === 'Weak match') return <AlertTriangle size={16} />
  return <XCircle size={16} />
}

function getRecommendationClass(rec: string | null) {
  if (!rec) return 'tf-badge'
  if (rec === 'Strong match') return 'tf-badge tf-badge-success'
  if (rec === 'Potential match') return 'tf-badge tf-badge-warning'
  if (rec === 'Weak match') return 'tf-badge tf-badge-danger'
  return 'tf-badge tf-badge-danger'
}

export default function Leaderboard({ candidates }: LeaderboardProps) {
  const [expandedId, setExpandedId] = useState<string | null>(null)

  if (!candidates.length) {
    return (
      <div style={{ textAlign: 'center', padding: '3rem 0', color: 'var(--text-muted)' }}>
        No candidates evaluated yet. Upload resumes and start screening.
      </div>
    )
  }

  return (
    <div className="tf-table-wrapper">
      <table className="tf-table">
        <thead>
          <tr>
            <th>Rank</th>
            <th>Candidate</th>
            <th>Score</th>
            <th>Recommendation</th>
            <th>Summary</th>
            <th>Status</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {candidates.map((c, idx) => (
            <React.Fragment key={c.candidate_id}>
              <tr style={{ cursor: 'pointer' }} onClick={() => setExpandedId(expandedId === c.candidate_id ? null : c.candidate_id)}>
                <td style={{ fontWeight: 700, color: 'var(--primary)' }}>#{idx + 1}</td>
                <td>
                  <div style={{ fontWeight: 600, color: 'var(--text-main)', marginBottom: '0.25rem' }}>
                    {c.stage3_response?.candidate_name || c.filename}
                  </div>
                  <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>{c.filename}</div>
                </td>
                <td>
                  <span style={{ fontSize: '1.25rem', fontWeight: 700, color: 'var(--text-main)' }}>{c.overall_score ?? '-'}</span>
                  <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>/100</span>
                </td>
                <td>
                  <span className={getRecommendationClass(c.recommendation)}>
                    {getRecommendationIcon(c.recommendation)}
                    {c.recommendation || 'Pending'}
                  </span>
                </td>
                <td style={{ maxWidth: '250px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', fontSize: '0.875rem' }}>
                  {c.one_line_summary || '-'}
                </td>
                <td>
                  <span className={`tf-badge ${
                    c.status === 'scored' ? 'tf-badge-success' :
                    c.status === 'failed' ? 'tf-badge-danger' :
                    'tf-badge-primary'
                  }`}>
                    {c.status}
                  </span>
                </td>
                <td style={{ textAlign: 'right' }}>
                  <button
                    onClick={(e) => { e.stopPropagation(); setExpandedId(expandedId === c.candidate_id ? null : c.candidate_id) }}
                    style={{ background: 'none', border: 'none', color: 'var(--text-muted)', cursor: 'pointer' }}
                  >
                    {expandedId === c.candidate_id ? <ChevronUp size={20} /> : <ChevronDown size={20} />}
                  </button>
                </td>
              </tr>
              {expandedId === c.candidate_id && c.stage3_response && (
                <tr>
                  <td colSpan={7} style={{ padding: '0 1.5rem', background: 'rgba(0,0,0,0.2)', borderBottom: '1px solid var(--surface-border)' }}>
                    <CandidateDetail candidate={c} />
                  </td>
                </tr>
              )}
            </React.Fragment>
          ))}
        </tbody>
      </table>
    </div>
  )
}
