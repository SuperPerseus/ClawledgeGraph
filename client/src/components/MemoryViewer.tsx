import { useEffect, useMemo, useState } from 'react'
import type { UserMemory } from '../types'
import { fetchMemories, deleteMemory } from '../api'

interface Props {
  user?: { userId: string; username: string; token: string } | null
}

export default function MemoryViewer({ user }: Props) {
  const [memories, setMemories] = useState<UserMemory[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [query, setQuery] = useState('')
  const [deletingId, setDeletingId] = useState<string | null>(null)

  const handleDelete = async (memoryId: string) => {
    if (!user || deletingId) return
    if (!confirm('确定要删除这条记忆吗？此操作不可撤销。')) return
    setDeletingId(memoryId)
    try {
      await deleteMemory(user.token, memoryId)
      // 从本地状态中移除，避免重新拉取
      setMemories((prev) => prev.filter((m) => m.id !== memoryId))
    } catch (e: unknown) {
      alert(e instanceof Error ? e.message : '删除失败')
    } finally {
      setDeletingId(null)
    }
  }

  const load = async () => {
    if (!user) return
    setLoading(true)
    setError(null)
    try {
      const data = await fetchMemories(user.token)
      setMemories(data)
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : '加载失败')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.token])

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return memories
    return memories.filter(
      (m) =>
        m.head.toLowerCase().includes(q) ||
        m.relation.toLowerCase().includes(q) ||
        m.tail.toLowerCase().includes(q) ||
        m.head_type.toLowerCase().includes(q) ||
        m.tail_type.toLowerCase().includes(q)
    )
  }, [memories, query])

  if (!user) {
    return (
      <div
        style={{
          height: '100%',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          color: 'var(--text-muted)',
          fontSize: 14,
        }}
      >
        请先登录后查看个人记忆
      </div>
    )
  }

  return (
    <div
      style={{
        height: '100%',
        display: 'flex',
        flexDirection: 'column',
        background: 'var(--bg-base)',
      }}
    >
      {/* 顶部工具栏 */}
      <div
        style={{
          padding: '16px 24px',
          borderBottom: '1px solid var(--border)',
          display: 'flex',
          alignItems: 'center',
          gap: 12,
          background: 'var(--bg-surface)',
        }}
      >
        <input
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="搜索记忆（实体、关系、类型）"
          style={{
            flex: 1,
            maxWidth: 360,
            padding: '8px 12px',
            borderRadius: 8,
            border: '1px solid var(--border)',
            background: 'var(--bg-input)',
            color: 'var(--text-primary)',
            fontSize: 14,
            outline: 'none',
          }}
        />
        <button
          onClick={load}
          disabled={loading}
          style={{
            padding: '8px 16px',
            borderRadius: 8,
            border: 'none',
            background: loading ? 'var(--bg-raised)' : 'var(--accent)',
            color: loading ? 'var(--text-muted)' : '#fff',
            fontSize: 14,
            cursor: loading ? 'not-allowed' : 'pointer',
          }}
        >
          {loading ? '加载中...' : '刷新'}
        </button>
        <span style={{ marginLeft: 'auto', fontSize: 13, color: 'var(--text-secondary)' }}>
          共 {filtered.length} 条记忆
        </span>
      </div>

      {/* 内容区 */}
      <div style={{ flex: 1, overflow: 'auto', padding: '16px 24px' }}>
        {error && (
          <div
            style={{
              padding: 12,
              borderRadius: 8,
              background: 'rgba(239,68,68,0.1)',
              color: 'var(--danger, #ef4444)',
              marginBottom: 16,
              fontSize: 14,
            }}
          >
            {error}
          </div>
        )}

        {memories.length === 0 && !loading && !error && (
          <div
            style={{
              textAlign: 'center',
              marginTop: 80,
              color: 'var(--text-muted)',
              fontSize: 14,
            }}
          >
            暂无记忆数据，去对话页开启记忆功能并进行对话吧
          </div>
        )}

        {memories.length > 0 && filtered.length === 0 && !loading && (
          <div
            style={{
              textAlign: 'center',
              marginTop: 80,
              color: 'var(--text-muted)',
              fontSize: 14,
            }}
          >
            没有匹配的记忆
          </div>
        )}

        {filtered.length > 0 && (
          <table
            style={{
              width: '100%',
              borderCollapse: 'collapse',
              fontSize: 14,
              background: 'var(--bg-surface)',
              borderRadius: 8,
              overflow: 'hidden',
            }}
          >
            <thead>
              <tr style={{ background: 'var(--bg-raised)' }}>
                <th
                  style={{
                    padding: '12px 16px',
                    textAlign: 'left',
                    fontWeight: 600,
                    color: 'var(--text-secondary)',
                    borderBottom: '1px solid var(--border)',
                  }}
                >
                  实体
                </th>
                <th
                  style={{
                    padding: '12px 16px',
                    textAlign: 'left',
                    fontWeight: 600,
                    color: 'var(--text-secondary)',
                    borderBottom: '1px solid var(--border)',
                  }}
                >
                  类型
                </th>
                <th
                  style={{
                    padding: '12px 16px',
                    textAlign: 'left',
                    fontWeight: 600,
                    color: 'var(--text-secondary)',
                    borderBottom: '1px solid var(--border)',
                  }}
                >
                  关系
                </th>
                <th
                  style={{
                    padding: '12px 16px',
                    textAlign: 'left',
                    fontWeight: 600,
                    color: 'var(--text-secondary)',
                    borderBottom: '1px solid var(--border)',
                  }}
                >
                  目标实体
                </th>
                <th
                  style={{
                    padding: '12px 16px',
                    textAlign: 'left',
                    fontWeight: 600,
                    color: 'var(--text-secondary)',
                    borderBottom: '1px solid var(--border)',
                  }}
                >
                  目标类型
                </th>
                <th
                  style={{
                    padding: '12px 16px',
                    textAlign: 'center',
                    fontWeight: 600,
                    color: 'var(--text-secondary)',
                    borderBottom: '1px solid var(--border)',
                    width: 72,
                  }}
                >
                  操作
                </th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((m, idx) => (
                <tr
                  key={m.id}
                  style={{
                    borderBottom:
                      idx < filtered.length - 1 ? '1px solid var(--border)' : undefined,
                  }}
                >
                  <td style={{ padding: '12px 16px', color: 'var(--text-primary)' }}>
                    {m.head}
                  </td>
                  <td style={{ padding: '12px 16px', color: 'var(--text-secondary)' }}>
                    {m.head_type}
                  </td>
                  <td style={{ padding: '12px 16px', color: 'var(--accent)', fontWeight: 500 }}>
                    {m.relation}
                  </td>
                  <td style={{ padding: '12px 16px', color: 'var(--text-primary)' }}>
                    {m.tail}
                  </td>
                  <td style={{ padding: '12px 16px', color: 'var(--text-secondary)' }}>
                    {m.tail_type}
                  </td>
                  <td style={{ padding: '12px 16px', textAlign: 'center' }}>
                    <button
                      onClick={() => handleDelete(m.id)}
                      disabled={deletingId === m.id}
                      title="删除这条记忆"
                      style={{
                        padding: '4px 10px',
                        borderRadius: 6,
                        border: '1px solid var(--danger, #ef4444)',
                        background: deletingId === m.id ? 'var(--bg-raised)' : 'transparent',
                        color: deletingId === m.id ? 'var(--text-muted)' : 'var(--danger, #ef4444)',
                        fontSize: 13,
                        cursor: deletingId === m.id ? 'not-allowed' : 'pointer',
                        lineHeight: 1,
                      }}
                    >
                      {deletingId === m.id ? '...' : '删除'}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}
