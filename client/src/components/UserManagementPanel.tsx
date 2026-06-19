import { useEffect, useState, useCallback } from 'react'
import { fetchAllUsers, deleteUser, type AdminUser } from '../api'

interface Props {
  token: string
  /** 当前登录管理员的 user_id，用于禁用自删除按钮 */
  currentUserId: string
}

export default function UserManagementPanel({ token, currentUserId }: Props) {
  const [users, setUsers] = useState<AdminUser[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [deletingId, setDeletingId] = useState<string | null>(null)

  const refresh = useCallback(() => {
    setLoading(true)
    setError(null)
    fetchAllUsers(token)
      .then(list => setUsers(list))
      .catch(e => setError((e as Error).message))
      .finally(() => setLoading(false))
  }, [token])

  useEffect(() => { refresh() }, [refresh])

  async function handleDelete(u: AdminUser) {
    if (u.username === 'admin') return
    if (u.user_id === currentUserId) return
    const ok = window.confirm(
      `确认删除用户 "${u.username}"？\n` +
      `将级联删除其全部对话、记忆和 Neo4j 个人子图，此操作不可恢复。`,
    )
    if (!ok) return

    setDeletingId(u.user_id)
    try {
      await deleteUser(token, u.user_id)
      setUsers(prev => prev.filter(x => x.user_id !== u.user_id))
    } catch (e) {
      alert(`删除失败: ${(e as Error).message}`)
    } finally {
      setDeletingId(null)
    }
  }

  return (
    <div style={{ height: '100%', overflowY: 'auto', padding: '24px 32px' }}>
      <div style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        marginBottom: 16,
      }}>
        <div style={{ fontSize: 16, fontWeight: 600, color: 'var(--text-primary)' }}>
          用户管理
        </div>
        <button
          onClick={refresh}
          disabled={loading}
          style={{
            padding: '6px 14px',
            fontSize: 13,
            border: '1px solid var(--border)',
            borderRadius: 6,
            background: 'var(--bg-surface)',
            color: 'var(--text-primary)',
            cursor: loading ? 'wait' : 'pointer',
          }}
        >
          {loading ? '加载中…' : '刷新'}
        </button>
      </div>

      {error && (
        <div style={{
          padding: '10px 14px',
          marginBottom: 12,
          borderRadius: 6,
          background: 'var(--danger-muted, #fee)',
          color: 'var(--danger, #c33)',
          fontSize: 13,
        }}>
          {error}
        </div>
      )}

      <div style={{
        border: '1px solid var(--border)',
        borderRadius: 8,
        overflow: 'hidden',
        background: 'var(--bg-surface)',
      }}>
        <table style={{
          width: '100%',
          borderCollapse: 'collapse',
          fontSize: 13,
        }}>
          <thead>
            <tr style={{ background: 'var(--bg-raised)', textAlign: 'left' }}>
              <th style={thStyle}>用户名</th>
              <th style={thStyle}>用户 ID</th>
              <th style={thStyle}>Neo4j 标签</th>
              <th style={thStyle}>创建时间</th>
              <th style={{ ...thStyle, width: 90, textAlign: 'right' }}>操作</th>
            </tr>
          </thead>
          <tbody>
            {users.length === 0 && !loading && (
              <tr>
                <td colSpan={5} style={{ padding: 20, textAlign: 'center', color: 'var(--text-muted)' }}>
                  暂无用户
                </td>
              </tr>
            )}
            {users.map(u => {
              const isSelf = u.user_id === currentUserId
              const isAdmin = u.username === 'admin'
              const disabled = isSelf || isAdmin
              const isDeleting = deletingId === u.user_id
              return (
                <tr key={u.user_id} style={{ borderTop: '1px solid var(--border)' }}>
                  <td style={tdStyle}>
                    <span style={{ fontWeight: 500, color: 'var(--text-primary)' }}>
                      {u.username}
                    </span>
                    {isAdmin && (
                      <span style={badgeStyle}>管理员</span>
                    )}
                    {isSelf && !isAdmin && (
                      <span style={badgeStyle}>当前账号</span>
                    )}
                  </td>
                  <td style={{ ...tdStyle, fontFamily: 'monospace', fontSize: 11, color: 'var(--text-dim)' }}>
                    {u.user_id}
                  </td>
                  <td style={{ ...tdStyle, fontFamily: 'monospace', fontSize: 11, color: 'var(--text-secondary)' }}>
                    {u.neo4j_label}
                  </td>
                  <td style={{ ...tdStyle, color: 'var(--text-secondary)' }}>
                    {new Date(u.created_at).toLocaleString()}
                  </td>
                  <td style={{ ...tdStyle, textAlign: 'right' }}>
                    <button
                      onClick={() => handleDelete(u)}
                      disabled={disabled || isDeleting}
                      title={isAdmin ? '不能删除管理员账号' : isSelf ? '不能删除当前登录账号' : '删除用户及其全部数据'}
                      style={{
                        padding: '4px 10px',
                        fontSize: 12,
                        border: '1px solid var(--border)',
                        borderRadius: 4,
                        background: 'transparent',
                        color: disabled ? 'var(--text-muted)' : 'var(--danger, #c33)',
                        cursor: disabled || isDeleting ? 'not-allowed' : 'pointer',
                        opacity: disabled ? 0.5 : 1,
                      }}
                    >
                      {isDeleting ? '删除中…' : '删除'}
                    </button>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}

const thStyle: React.CSSProperties = {
  padding: '10px 14px',
  fontSize: 12,
  color: 'var(--text-muted)',
  fontWeight: 500,
  textTransform: 'uppercase',
  letterSpacing: '0.04em',
}

const tdStyle: React.CSSProperties = {
  padding: '10px 14px',
  verticalAlign: 'middle',
}

const badgeStyle: React.CSSProperties = {
  display: 'inline-block',
  marginLeft: 8,
  padding: '1px 6px',
  fontSize: 10,
  borderRadius: 3,
  background: 'var(--bg-raised)',
  color: 'var(--text-secondary)',
  fontWeight: 500,
}
