import { useState } from 'react'
import { triggerMemory, type MemoryTriggerResult } from '../api'

interface MemoryTriggerButtonProps {
  dialogue: string
  token: string
  onSuccess?: (result: MemoryTriggerResult) => void
}

export default function MemoryTriggerButton({ dialogue, token, onSuccess }: MemoryTriggerButtonProps) {
  const [loading, setLoading] = useState(false)
  const [showResult, setShowResult] = useState(false)
  const [result, setResult] = useState<MemoryTriggerResult | null>(null)

  const handleTrigger = async () => {
    if (!dialogue.trim()) return

    setLoading(true)
    try {
      const data = await triggerMemory(token, dialogue)
      setResult(data)
      setShowResult(true)
      onSuccess?.(data)
    } catch (err) {
      alert(err instanceof Error ? err.message : '网络错误，请稍后重试')
    } finally {
      setLoading(false)
    }
  }

  if (showResult && result) {
    return (
      <div
        style={{
          padding: '12px 16px',
          background: 'var(--bg-raised)',
          borderRadius: 8,
          fontSize: 13,
          color: 'var(--text-secondary)',
        }}
      >
        <div style={{ fontWeight: 500, marginBottom: 8, color: 'var(--accent)' }}>
          记忆已更新
        </div>
        <div style={{ display: 'flex', gap: 16 }}>
          {result.forgotten > 0 && <span>遗忘: {result.forgotten}</span>}
          {result.updated > 0 && <span>更新: {result.updated}</span>}
          {result.added > 0 && <span>新增: {result.added}</span>}
          <span>总计: {result.final_count}</span>
        </div>
        <button
          onClick={() => setShowResult(false)}
          style={{
            marginTop: 8,
            background: 'none',
            border: 'none',
            color: 'var(--accent)',
            fontSize: 12,
            cursor: 'pointer',
          }}
        >
          关闭
        </button>
      </div>
    )
  }

  return (
    <button
      onClick={handleTrigger}
      disabled={loading || !dialogue.trim()}
      style={{
        padding: '8px 16px',
        background: 'var(--bg-raised)',
        color: 'var(--accent)',
        border: '1px solid var(--accent)',
        borderRadius: 6,
        fontSize: 13,
        cursor: loading || !dialogue.trim() ? 'not-allowed' : 'pointer',
        opacity: loading || !dialogue.trim() ? 0.6 : 1,
        display: 'flex',
        alignItems: 'center',
        gap: 6,
      }}
    >
      {loading ? (
        <>
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <circle cx="12" cy="12" r="10" strokeDasharray="60" strokeDashoffset="40">
              <animateTransform attributeName="transform" type="rotate" from="0 12 12" to="360 12 12" dur="1s" repeatCount="indefinite"/>
            </circle>
          </svg>
          处理中...
        </>
      ) : (
        <>
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/>
            <polyline points="17 21 17 13 7 13 7 21"/>
            <polyline points="7 3 7 8 15 8"/>
          </svg>
          进行记忆
        </>
      )}
    </button>
  )
}
