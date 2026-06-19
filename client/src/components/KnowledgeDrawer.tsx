import { useState } from 'react'
import type { Pipeline } from '../types'
import { useTheme } from '../theme'
import PipelineBuilder from './PipelineBuilder'

interface Props {
  pipelines: Pipeline[]
  selectedId: string | null
  onSelect: (id: string) => void
  disabled: boolean
  loading: boolean
  /** 追加成功后刷新列表 */
  onRefresh?: () => void
}

function statusLabel(status: string, colors: { success: { text: string; bg: string }; warning: { text: string; bg: string }; danger: { text: string; bg: string } }): { text: string; color: string; bg: string } {
  const s = status.toLowerCase()
  if (['completed', 'done'].includes(s))           return { text: '已完成', color: colors.success.text, bg: colors.success.bg }
  if (['running', 'processing'].includes(s))       return { text: '处理中', color: colors.warning.text, bg: colors.warning.bg }
  if (['appending'].includes(s))                    return { text: '追加中', color: colors.warning.text, bg: colors.warning.bg }
  if (['failed', 'error'].includes(s))             return { text: '失败',   color: colors.danger.text,  bg: colors.danger.bg }
  return { text: status, color: 'var(--text-secondary)', bg: 'var(--bg-raised)' }
}

export default function KnowledgeDrawer({ pipelines, selectedId, onSelect, disabled, loading, onRefresh }: Props) {
  const [open, setOpen] = useState(false)
  const [appendTarget, setAppendTarget] = useState<string | null>(null)
  const { colors } = useTheme()

  const isSelectable = (p: Pipeline) => ['completed', 'done'].includes(p.status.toLowerCase())

  return (
    <>
      {/* 收起时的侧边按钮 */}
      {!open && (
        <button
          onClick={() => setOpen(true)}
          style={{
            position: 'absolute', right: 0, top: '50%', transform: 'translateY(-50%)',
            zIndex: 10, background: 'var(--accent)', color: '#fff', border: 'none',
            borderRadius: '8px 0 0 8px', padding: '12px 6px', cursor: 'pointer',
            writingMode: 'vertical-rl', fontSize: '0.82rem', fontWeight: 600,
            letterSpacing: 2, boxShadow: '-2px 0 8px rgba(0,0,0,0.08)',
          }}
        >
          知识库
        </button>
      )}

      {/* 抽屉面板 */}
      <div style={{
        position: 'absolute', right: 0, top: 0, bottom: 0,
        width: open ? 320 : 0, overflow: 'hidden',
        transition: 'width 0.25s ease', zIndex: 20,
        background: 'var(--bg-surface)',
        borderLeft: open ? '1px solid var(--border)' : 'none',
        boxShadow: open ? '-4px 0 16px rgba(0,0,0,0.18)' : 'none',
        display: 'flex', flexDirection: 'column',
      }}>
        {/* 抽屉头部 */}
        <div style={{
          padding: '14px 16px', borderBottom: '1px solid var(--border)',
          display: 'flex', alignItems: 'center', justifyContent: 'space-between',
        }}>
          <span style={{ fontSize: '0.95rem', fontWeight: 600, color: 'var(--text-primary)' }}>知识库</span>
          <button onClick={() => setOpen(false)} style={{
            background: 'transparent', border: 'none', cursor: 'pointer',
            fontSize: '1.1rem', color: 'var(--text-secondary)', padding: '2px 6px', borderRadius: 4,
          }}>✕</button>
        </div>

        {/* 追加面板（覆盖列表区域） */}
        {appendTarget && (
          <div style={{ flex: 1, overflowY: 'auto', padding: '8px 12px' }}>
            <PipelineBuilder
              mode="append"
              pipelineId={appendTarget}
              onBuilt={() => {
                setAppendTarget(null)
                onRefresh?.()
              }}
              onClose={() => setAppendTarget(null)}
            />
          </div>
        )}

        {/* 列表 */}
        {!appendTarget && (
          <div style={{ flex: 1, overflowY: 'auto', padding: '8px 12px' }}>
            {loading && (
              <div style={{ color: 'var(--text-muted)', textAlign: 'center', padding: 24, fontSize: '0.85rem' }}>
                加载中...
              </div>
            )}
            {!loading && pipelines.length === 0 && (
              <div style={{ color: 'var(--text-muted)', textAlign: 'center', padding: 24, fontSize: '0.85rem' }}>
                暂无知识库
              </div>
            )}
            {pipelines.map((p) => {
              const active    = p.pipeline_id === selectedId
              const canSelect = isSelectable(p) && !disabled
              const canAppend = isSelectable(p)
              const st        = statusLabel(p.status, colors.status)
              const filesArr = Array.isArray(p.files) ? p.files : []
              const fileCount = filesArr.filter(f => f.status === 'done').length || p.batch_count || 0
              return (
                <div
                  key={p.pipeline_id}
                  onClick={() => canSelect && onSelect(p.pipeline_id)}
                  style={{
                    padding: '10px 12px', marginBottom: 6, borderRadius: 8,
                    border: active ? `2px solid var(--accent)` : '1px solid var(--border)',
                    background: active ? 'var(--bg-raised)' : 'var(--bg-base)',
                    cursor: canSelect ? 'pointer' : 'default',
                    opacity: canSelect || active ? 1 : 0.55,
                    transition: 'all 0.15s',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
                    <span style={{
                      fontSize: '0.7rem', padding: '1px 6px', borderRadius: 4,
                      background: st.bg, color: st.color, fontWeight: 600,
                    }}>{st.text}</span>
                    {active && (
                      <span style={{ fontSize: '0.7rem', color: 'var(--accent)', fontWeight: 600 }}>当前</span>
                    )}
                    {fileCount > 0 && (
                      <span style={{
                        fontSize: '0.65rem', padding: '1px 5px', borderRadius: 4,
                        background: 'var(--bg-raised)', color: 'var(--text-secondary)',
                        fontWeight: 500, marginLeft: 'auto',
                      }}>
                        {fileCount} 文件
                      </span>
                    )}
                  </div>
                  <div style={{
                    fontSize: '0.82rem', fontWeight: 500, color: 'var(--text-primary)',
                    overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                  }}>{p.alias || p.pipeline_id}</div>
                  {p.alias && (
                    <div style={{
                      fontSize: '0.7rem', color: 'var(--text-dim)', fontFamily: 'monospace',
                      overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                    }}>{p.pipeline_id}</div>
                  )}
                  <div style={{
                    display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                    marginTop: 4,
                  }}>
                    <span style={{ fontSize: '0.72rem', color: 'var(--text-dim)' }}>
                      {p.embedding_model || '—'}
                    </span>
                    {canAppend && (
                      <button
                        onClick={(e) => {
                          e.stopPropagation()
                          setAppendTarget(p.pipeline_id)
                        }}
                        title="追加文件"
                        style={{
                          background: 'var(--accent)',
                          color: '#fff',
                          border: 'none',
                          borderRadius: 4,
                          padding: '2px 8px',
                          fontSize: '0.72rem',
                          cursor: 'pointer',
                          fontWeight: 600,
                          lineHeight: 1.4,
                        }}
                      >
                        + 追加
                      </button>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        )}

        {disabled && selectedId && (
          <div style={{
            padding: '8px 16px', borderTop: '1px solid var(--border)',
            fontSize: '0.72rem', color: 'var(--danger)', textAlign: 'center',
          }}>
            对话中不可切换知识库
          </div>
        )}
      </div>
    </>
  )
}
