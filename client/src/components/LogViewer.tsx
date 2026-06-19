import { useEffect, useRef, useState } from 'react'
import type { Pipeline, PipelineFileInfo } from '../types'
import { fetchLogs, fetchLogsList, deleteLog, fetchPipelineFiles } from '../api'
import { useTheme } from '../theme'

interface Props {
  pipelines: Pipeline[]
  onStatusChange?: () => void
}

function pipelineLabel(p: Pipeline): string {
  return p.alias || p.pipeline_id
}

function statusColor(status: string, colors: { success: string; danger: string; warning: string }): string {
  if (status === 'completed') return colors.success
  if (status === 'failed')    return colors.danger
  return colors.warning
}

export default function LogViewer({ pipelines, onStatusChange }: Props) {
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [logs, setLogs]             = useState<string>('')
  const [loading, setLoading]       = useState(false)
  const [hoverId, setHoverId]       = useState<string | null>(null)
  const [logIds, setLogIds]         = useState<Set<string>>(new Set())
  const [files, setFiles]           = useState<PipelineFileInfo[]>([])
  const [selectedBatch, setSelectedBatch] = useState<string | null>(null)
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null)
  const logBoxRef   = useRef<HTMLPreElement>(null)
  const { colors } = useTheme()
  const statusColors = {
    success: colors.status.success.text,
    danger:  colors.status.danger.text,
    warning: colors.status.warning.text,
  }

  const refreshLogIds = async () => {
    try {
      const ids = await fetchLogsList()
      setLogIds(new Set(ids))
    } catch { /* silent */ }
  }

  useEffect(() => { refreshLogIds() }, [pipelines.length])

  const visiblePipelines  = pipelines.filter(p => logIds.has(p.pipeline_id))
  const selectedPipeline  = visiblePipelines.find(p => p.pipeline_id === selectedId)
  const isRunning         = selectedPipeline?.status === 'running' || selectedPipeline?.status === 'appending'

  useEffect(() => {
    if (selectedId && !logIds.has(selectedId)) {
      setSelectedId(null)
      setLogs('')
      setFiles([])
      setSelectedBatch(null)
    }
  }, [logIds, selectedId])

  // 当未选择批次但文件列表已加载时，自动选择最新批次
  useEffect(() => {
    if (!selectedBatch && files.length > 0) {
      setSelectedBatch(files[files.length - 1].batch_id)
    }
  }, [files, selectedBatch])

  // 加载文件列表（批次列表）
  const loadFiles = async (pipelineId: string) => {
    try {
      const f = await fetchPipelineFiles(pipelineId)
      setFiles(f)
    } catch {
      setFiles([])
    }
  }

  const loadLogs = async (id: string, batchId?: string | null) => {
    try {
      const text = await fetchLogs(id, batchId ?? undefined)
      setLogs(text)
      requestAnimationFrame(() => {
        if (logBoxRef.current) logBoxRef.current.scrollTop = logBoxRef.current.scrollHeight
      })
    } catch { /* silent */ }
  }

  // 检测 pipeline 从 running/appending 变为终态时通知父组件刷新
  const prevRunningRef = useRef<Set<string>>(new Set())
  useEffect(() => {
    const currentRunning = new Set(
      pipelines.filter(p => p.status === 'running' || p.status === 'appending').map(p => p.pipeline_id)
    )
    const prev = prevRunningRef.current
    let changed = false
    for (const id of prev) {
      if (!currentRunning.has(id)) { changed = true; break }
    }
    prevRunningRef.current = currentRunning
    if (changed) onStatusChange?.()
  }, [pipelines, onStatusChange])

  useEffect(() => {
    if (!selectedId) return
    setLoading(true)
    // 加载文件列表和日志
    loadFiles(selectedId)
    loadLogs(selectedId, selectedBatch).finally(() => setLoading(false))

    if (isRunning) {
      intervalRef.current = setInterval(() => {
        loadLogs(selectedId, selectedBatch)
        loadFiles(selectedId)
      }, 3000)
    }

    return () => {
      if (intervalRef.current) { clearInterval(intervalRef.current); intervalRef.current = null }
    }
  }, [selectedId, selectedBatch, isRunning])

  const selectPipeline = (id: string) => {
    if (intervalRef.current) { clearInterval(intervalRef.current); intervalRef.current = null }
    setLogs('')
    setFiles([])
    setSelectedBatch(null)
    setSelectedId(id)
  }

  const handleDeleteLog = async (e: React.MouseEvent, pipelineId: string) => {
    e.stopPropagation()
    try {
      await deleteLog(pipelineId)
      setLogIds(prev => { const next = new Set(prev); next.delete(pipelineId); return next })
      if (selectedId === pipelineId) { setSelectedId(null); setLogs(''); setFiles([]); setSelectedBatch(null) }
    } catch { /* silent */ }
  }

  return (
    <div style={{ display: 'flex', height: '100%', overflow: 'hidden' }}>
      {/* 左侧列表 */}
      <div style={{
        width: 240,
        borderRight: '1px solid var(--border)',
        display: 'flex', flexDirection: 'column',
        background: 'var(--bg-surface)', flexShrink: 0,
      }}>
        <div style={{
          padding: '12px 14px', fontSize: 12, color: 'var(--text-secondary)',
          borderBottom: '1px solid var(--border)', fontWeight: 500,
          letterSpacing: '0.04em', textTransform: 'uppercase',
        }}>
          知识库列表
        </div>
        <div style={{ flex: 1, overflowY: 'auto' }}>
          {visiblePipelines.length === 0 && (
            <div style={{ padding: '16px 14px', color: 'var(--text-muted)', fontSize: 13 }}>暂无日志</div>
          )}
          {visiblePipelines.map(p => (
            <div
              key={p.pipeline_id}
              onClick={() => selectPipeline(p.pipeline_id)}
              onMouseEnter={() => setHoverId(p.pipeline_id)}
              onMouseLeave={() => setHoverId(null)}
              style={{
                padding: '10px 14px', cursor: 'pointer',
                background: selectedId === p.pipeline_id ? 'var(--bg-raised)' : 'transparent',
                borderLeft: `3px solid ${selectedId === p.pipeline_id ? 'var(--accent)' : 'transparent'}`,
                transition: 'all 0.1s', position: 'relative',
              }}
            >
              <div style={{
                fontSize: 13, color: 'var(--text-primary)', fontWeight: 500, marginBottom: 3,
                paddingRight: hoverId === p.pipeline_id ? 24 : 0,
                overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
              }}>
                {pipelineLabel(p)}
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                <span style={{ display: 'inline-block', width: 6, height: 6, borderRadius: '50%', background: statusColor(p.status, statusColors) }} />
                <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>{p.status}</span>
              </div>
              {hoverId === p.pipeline_id && (
                <button
                  onClick={(e) => handleDeleteLog(e, p.pipeline_id)}
                  title="删除日志"
                  style={{
                    position: 'absolute', right: 8, top: '50%', transform: 'translateY(-50%)',
                    background: 'transparent', border: 'none', color: 'var(--danger)',
                    cursor: 'pointer', fontSize: '0.9rem', padding: '2px 6px',
                    borderRadius: 4, lineHeight: 1,
                  }}
                >
                  ×
                </button>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* 右侧日志 */}
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
        {!selectedId || !selectedPipeline ? (
          <div style={{
            flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center',
            color: 'var(--text-muted)', fontSize: 14,
          }}>
            选择左侧知识库查看构建日志
          </div>
        ) : (
          <>
            {/* 顶部状态栏 */}
            <div style={{
              padding: '8px 16px', borderBottom: '1px solid var(--border)',
              fontSize: 12, color: 'var(--text-secondary)',
              background: 'var(--bg-surface)',
              display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0,
            }}>
              <span>{pipelineLabel(selectedPipeline)}</span>
              <span style={{ color: statusColor(selectedPipeline.status, statusColors) }}>{selectedPipeline.status}</span>
              {loading && <span style={{ color: 'var(--text-muted)' }}>加载中...</span>}
              {isRunning && (
                <span style={{ color: 'var(--warning)', marginLeft: 'auto', fontSize: 11 }}>
                  自动刷新中 (3s)
                </span>
              )}
            </div>

            {/* 批次切换器（多批次时显示） */}
            {files.length > 1 && (
              <div style={{
                padding: '6px 16px',
                borderBottom: '1px solid var(--border)',
                background: 'var(--bg-surface)',
                display: 'flex', alignItems: 'center', gap: 6,
                flexShrink: 0, flexWrap: 'wrap',
                fontSize: 11,
              }}>
                <span style={{ color: 'var(--text-muted)', marginRight: 4 }}>批次:</span>
                {files.map((f, i) => {
                  const isActive = selectedBatch === f.batch_id
                  const batchStatusColor =
                    f.status === 'done' ? colors.status.success.text :
                    f.status === 'failed' ? colors.status.danger.text :
                    colors.status.warning.text
                  return (
                    <button
                      key={f.batch_id}
                      onClick={() => setSelectedBatch(f.batch_id)}
                      title={`${f.source_name || f.source_type} | ${f.status} | ${f.batch_id}`}
                      style={{
                        padding: '2px 8px', borderRadius: 4,
                        border: 'none', cursor: 'pointer', fontSize: 11,
                        background: isActive ? 'var(--accent)' : 'var(--bg-raised)',
                        color: isActive ? '#fff' : 'var(--text-secondary)',
                        display: 'flex', alignItems: 'center', gap: 4,
                      }}
                    >
                      <span style={{
                        display: 'inline-block', width: 5, height: 5,
                        borderRadius: '50%', background: batchStatusColor,
                      }} />
                      #{i + 1}
                    </button>
                  )
                })}
              </div>
            )}

            <pre
              ref={logBoxRef}
              style={{
                flex: 1, overflowY: 'auto', margin: 0,
                padding: '12px 16px',
                fontFamily: 'Consolas, "Courier New", monospace',
                fontSize: 12, color: 'var(--text-primary)',
                background: 'var(--bg-code)',
                lineHeight: 1.6, whiteSpace: 'pre-wrap', wordBreak: 'break-all',
              }}
            >
              {logs || '（暂无日志）'}
            </pre>
          </>
        )}
      </div>
    </div>
  )
}
