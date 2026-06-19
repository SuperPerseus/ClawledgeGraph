import { useEffect, useState } from 'react'
import type { PipelineFileInfo, PipelineStats } from '../types'
import { fetchPipelineFiles, fetchPipelineStats } from '../api'

interface Props {
  pipelineId: string
}

function statusDot(status: string): string {
  if (status === 'done') return 'var(--success)'
  if (status === 'failed') return 'var(--danger)'
  return 'var(--warning)'
}

export default function PipelineDetail({ pipelineId }: Props) {
  const [files, setFiles]   = useState<PipelineFileInfo[]>([])
  const [stats, setStats]   = useState<PipelineStats | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    setLoading(true)
    Promise.all([
      fetchPipelineFiles(pipelineId).catch(() => []),
      fetchPipelineStats(pipelineId).catch(() => null),
    ]).then(([f, s]) => {
      setFiles(f)
      setStats(s)
    }).finally(() => setLoading(false))
  }, [pipelineId])

  if (loading) {
    return (
      <div style={{ padding: '16px 14px', color: 'var(--text-muted)', fontSize: 13 }}>
        加载中...
      </div>
    )
  }

  return (
    <div style={{
      padding: '12px 14px', fontSize: 13,
      flex: 1, minHeight: 0,
      display: 'flex', flexDirection: 'column',
      overflow: 'hidden',
    }}>
      {/* 统计概览 — 固定高度，不参与滚动 */}
      {stats && (
        <div style={{ height: 88, marginBottom: 12, flexShrink: 0, overflow: 'hidden' }}>
          <div style={{
            fontSize: 11, color: 'var(--text-muted)',
            textTransform: 'uppercase', letterSpacing: '0.04em',
            marginBottom: 8, fontWeight: 500,
          }}>
            统计概览
          </div>
          <div style={{
            display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 8,
          }}>
            {([
              { label: '实体', value: stats.entity_count },
              { label: '关系', value: stats.relation_count },
              { label: '三元组', value: stats.triple_count },
            ]).map(item => (
              <div key={item.label} style={{
                background: 'var(--bg-raised)',
                borderRadius: 6,
                padding: '10px 12px',
                textAlign: 'center',
              }}>
                <div style={{ fontSize: 18, fontWeight: 600, color: 'var(--accent)' }}>
                  {item.value}
                </div>
                <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 2 }}>
                  {item.label}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* 文件列表 — 占据剩余空间，内部可滚动 */}
      <div style={{
        flex: 1, minHeight: 0,
        display: 'flex', flexDirection: 'column',
        overflow: 'hidden',
      }}>
        <div style={{
          fontSize: 11, color: 'var(--text-muted)',
          textTransform: 'uppercase', letterSpacing: '0.04em',
          marginBottom: 8, fontWeight: 500,
          flexShrink: 0,
        }}>
          已添加文件 ({files.length})
        </div>
        {files.length === 0 ? (
          <div style={{ color: 'var(--text-muted)', fontSize: 12, padding: '8px 0' }}>
            暂无文件记录
          </div>
        ) : (
          <div style={{
            flex: 1, minHeight: 0, overflowY: 'auto',
            display: 'flex', flexDirection: 'column', gap: 6,
            paddingRight: 4,
          }}>
            {files.map((f, i) => (
              <div key={f.batch_id} style={{
                background: 'var(--bg-raised)',
                borderRadius: 6,
                padding: '8px 10px',
                border: '1px solid var(--border)',
                flexShrink: 0,
              }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 3 }}>
                  <span style={{
                    display: 'inline-block', width: 6, height: 6,
                    borderRadius: '50%', background: statusDot(f.status),
                    flexShrink: 0,
                  }} />
                  <span style={{
                    fontSize: 12, fontWeight: 500, color: 'var(--text-primary)',
                    overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                    flex: 1,
                  }}>
                    {f.source_name || `#${i + 1}`}
                  </span>
                  <span style={{
                    fontSize: 10, color: 'var(--text-dim)',
                    padding: '1px 5px', borderRadius: 3,
                    background: 'var(--bg-base)',
                    flexShrink: 0,
                  }}>
                    #{i + 1}
                  </span>
                </div>
                <div style={{
                  display: 'flex', alignItems: 'center', gap: 8,
                  fontSize: 11, color: 'var(--text-dim)',
                }}>
                  <span>{f.source_type}</span>
                  <span>|</span>
                  <span>{f.status === 'done' ? '已完成' : f.status === 'running' ? '处理中' : '失败'}</span>
                  {f.created_at && (
                    <>
                      <span>|</span>
                      <span>{new Date(f.created_at).toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })}</span>
                    </>
                  )}
                </div>
                {f.error_msg && (
                  <div style={{
                    marginTop: 4, fontSize: 11, color: 'var(--danger)',
                    overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                  }}>
                    {f.error_msg}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
