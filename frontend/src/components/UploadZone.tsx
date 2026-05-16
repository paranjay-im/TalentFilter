import { useState, useCallback } from 'react'
import { Loader2, UploadCloud, FileText } from 'lucide-react'

interface UploadListItem {
  name: string
  size?: number
}

interface UploadZoneProps {
  label: string
  accept: string
  multiple?: boolean
  onFilesSelected: (files: File[]) => void
  disabled?: boolean
  files?: UploadListItem[]
  processingLabel?: string | null
}

export default function UploadZone({
  label,
  accept,
  multiple = false,
  onFilesSelected,
  disabled,
  files = [],
  processingLabel = null,
}: UploadZoneProps) {
  const [isDragOver, setIsDragOver] = useState(false)

  const handleDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault()
      setIsDragOver(false)
      if (disabled) return
      const files = Array.from(e.dataTransfer.files).filter((f) => {
        const ext = f.name.split('.').pop()?.toLowerCase()
        return accept.includes(ext || '')
      })
      if (files.length) {
        onFilesSelected(multiple ? files : [files[0]])
      }
    },
    [accept, multiple, onFilesSelected, disabled]
  )

  const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (disabled) return
    const files = Array.from(e.target.files || []).filter((f) => {
      const ext = f.name.split('.').pop()?.toLowerCase()
      return accept.includes(ext || '')
    })
    if (files.length) {
      onFilesSelected(multiple ? files : [files[0]])
    }
  }

  return (
    <div
      onDragOver={(e) => { e.preventDefault(); setIsDragOver(true) }}
      onDragLeave={() => setIsDragOver(false)}
      onDrop={handleDrop}
      className={`tf-upload-zone ${isDragOver ? 'drag-over' : ''} ${disabled ? 'disabled' : ''}`}
      style={{ opacity: disabled ? 0.5 : 1, pointerEvents: disabled ? 'none' : 'auto' }}
    >
      <input
        type="file"
        accept={accept}
        multiple={multiple}
        onChange={handleChange}
        disabled={disabled}
        className="hidden"
        style={{ display: 'none' }}
        id={`upload-${label.replace(/\s+/g, '-')}`}
      />
      <label htmlFor={`upload-${label.replace(/\s+/g, '-')}`} style={{ cursor: 'pointer', display: 'block' }}>
        <UploadCloud className="tf-upload-icon" size={48} style={{ margin: '0 auto', display: 'block' }} />
        <p style={{ fontWeight: 600, color: 'var(--text-main)', marginTop: '1rem' }}>{label}</p>
        <p style={{ fontSize: '0.875rem', color: 'var(--text-muted)', marginTop: '0.5rem' }}>Drag & drop or click to browse</p>
      </label>

      {processingLabel && (
        <div className="tf-upload-processing">
          <Loader2 size={14} className="tf-spinner" />
          <span>{processingLabel}</span>
        </div>
      )}

      {files.length > 0 && (
        <div className="tf-file-list">
          <div style={{ marginBottom: '0.5rem' }}>
            <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Selected files</span>
          </div>
          <div style={{ maxHeight: '150px', overflowY: 'auto' }}>
            {files.map((f, i) => (
              <div key={i} className="tf-file-item">
                <FileText size={16} color="var(--primary)" />
                <span style={{ flexGrow: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{f.name}</span>
                {typeof f.size === 'number' && (
                  <span style={{ color: 'var(--text-muted)', fontSize: '0.75rem' }}>{(f.size / 1024).toFixed(1)} KB</span>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
