import { useState, useRef, useCallback, useEffect } from 'react'
import type { Conversation } from '../types'

interface Props {
  conversations: Conversation[]
  activeId: string | null
  onSelect: (id: string) => void
  onNew: () => void
  onDelete: (id: string) => void
  width: number
  onWidthChange: (w: number) => void
}

function formatTime(ts: number): string {
  try { return new Date(ts).toLocaleString('zh-CN') } catch { return '' }
}

export default function Sidebar({ conversations, activeId, onSelect, onNew, onDelete, width, onWidthChange }: Props) {
  const [hoverId, setHoverId] = useState<string | null>(null)
  const dragging = useRef(false)

  const handleMouseDown = useCallback((e: React.MouseEvent) => {
    e.preventDefault()
    dragging.current = true
    document.body.style.cursor = 'col-resize'
    document.body.style.userSelect = 'none'
  }, [])

  useEffect(() => {
    const onMove = (e: MouseEvent) => {
      if (!dragging.current) return
      const newW = Math.max(180, Math.min(500, e.clientX))
      onWidthChange(newW)
    }
    const onUp = () => {
      if (dragging.current) {
        dragging.current = false
        document.body.style.cursor = ''
        document.body.style.userSelect = ''
      }
    }
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
    return () => {
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
    }
  }, [onWidthChange])

  return (
    <div style={{
      width, minWidth: 180,
      background: 'var(--bg-surface)',
      display: 'flex', flexDirection: 'column', overflow: 'hidden',
      position: 'relative',
    }}>
      {/* 新建对话按钮 */}
      <div style={{ padding: '14px 12px', borderBottom: '1px solid var(--border)' }}>
        <button onClick={onNew} style={{
          width: '100%', padding: '10px 0', borderRadius: 8,
          background: 'var(--accent)', color: '#fff', border: 'none',
          fontSize: '0.88rem', fontWeight: 600, cursor: 'pointer',
        }}>
          + 新建对话
        </button>
      </div>

      {/* 对话列表 */}
      <div style={{ flex: 1, overflowY: 'auto', padding: '6px 8px' }}>
        {conversations.length === 0 && (
          <div style={{ color: 'var(--text-muted)', textAlign: 'center', padding: 24, fontSize: '0.85rem' }}>
            暂无对话记录
          </div>
        )}
        {conversations.map((conv) => {
          const active  = conv.id === activeId
          const hovered = conv.id === hoverId
          return (
            <div
              key={conv.id}
              onClick={() => onSelect(conv.id)}
              onMouseEnter={() => setHoverId(conv.id)}
              onMouseLeave={() => setHoverId(null)}
              style={{
                padding: '10px 12px', marginBottom: 4, borderRadius: 8,
                background: active ? 'var(--bg-raised)' : hovered ? 'var(--bg-hover)' : 'transparent',
                cursor: 'pointer', position: 'relative',
                transition: 'background 0.15s',
                borderLeft: `3px solid ${active ? 'var(--accent)' : 'transparent'}`,
              }}
            >
              <div style={{
                fontSize: '0.85rem', fontWeight: 500, color: 'var(--text-primary)',
                overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                paddingRight: hovered ? 28 : 0,
              }}>
                {conv.title || '新对话'}
              </div>
              <div style={{ fontSize: '0.72rem', color: 'var(--text-dim)', marginTop: 3 }}>
                {formatTime(conv.createdAt)}
              </div>
              {hovered && (
                <button
                  onClick={(e) => { e.stopPropagation(); onDelete(conv.id) }}
                  style={{
                    position: 'absolute', right: 8, top: '50%', transform: 'translateY(-50%)',
                    background: 'transparent', border: 'none', color: 'var(--danger)',
                    cursor: 'pointer', fontSize: '0.9rem', padding: '2px 6px',
                    borderRadius: 4, lineHeight: 1,
                  }}
                  title="删除对话"
                >
                  ×
                </button>
              )}
            </div>
          )
        })}
      </div>

      {/* 右侧拖拽手柄 */}
      <div
        onMouseDown={handleMouseDown}
        style={{
          position: 'absolute', right: -3, top: 0, bottom: 0, width: 6,
          cursor: 'col-resize', zIndex: 5,
        }}
        onMouseEnter={e => (e.currentTarget.style.background = 'var(--accent-glow)')}
        onMouseLeave={e => { if (!dragging.current) e.currentTarget.style.background = 'transparent' }}
      />
    </div>
  )
}
