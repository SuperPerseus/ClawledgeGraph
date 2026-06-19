import { useState, useEffect, useCallback } from 'react'
import type { Pipeline, Conversation } from './types'
import {
  fetchPipelines, deletePipeline,
  fetchConversations, createConversation, updateConversation, deleteConversationRemote,
} from './api'
import {
  loadAllConversations, saveConversation, deleteConversation,
  loadUser, saveUser, clearUser, loadMemoryEnabled, saveMemoryEnabled,
} from './store'
import ChatPanel from './components/ChatPanel'
import Sidebar from './components/Sidebar'
import KnowledgeDrawer from './components/KnowledgeDrawer'
import GraphViewer from './components/GraphViewer'
import PipelineBuilder from './components/PipelineBuilder'
import LogViewer from './components/LogViewer'
import ThemeToggle from './components/ThemeToggle'
import AuthPanel from './components/AuthPanel'
import MemoryToggle from './components/MemoryToggle'
import MemoryViewer from './components/MemoryViewer'
import PipelineDetail from './components/PipelineDetail'
import UserManagementPanel from './components/UserManagementPanel'

type Tab = 'chat' | 'memory' | 'admin'

const TABS: { key: Tab; label: string }[] = [
  { key: 'chat',    label: '对话' },
  { key: 'memory',  label: '记忆' },
]

export default function App() {
  const [tab, setTab]                           = useState<Tab>('chat')
  const [pipelines, setPipelines]               = useState<Pipeline[]>([])
  const [completedPipelines, setCompletedPipelines] = useState<Pipeline[]>([])
  const [pipelineId, setPipelineId]             = useState<string | null>(null)
  const [conversations, setConversations]       = useState<Conversation[]>([])
  const [activeConvId, setActiveConvId]         = useState<string | null>(null)
  const [pipelineLoading, setPipelineLoading]   = useState(true)
  const [sidebarWidth, setSidebarWidth]         = useState(260)
  const [pendingNew, setPendingNew]             = useState(false)
  // 后台页面子标签
  type AdminSubTab = 'build' | 'logs' | 'users'
  const [adminSubTab, setAdminSubTab]           = useState<AdminSubTab>('build')
  // 构建页：选中的知识库（null = 新建模式）
  const [buildSelectedId, setBuildSelectedId]   = useState<string | null>(null)
  // 构建页右侧子标签：选中知识库后切换"追加文件"或"图谱预览"
  type BuildRightTab = 'append' | 'graph'
  const [buildRightTab, setBuildRightTab]       = useState<BuildRightTab>('append')

  // 用户状态
  const [user, setUser]                         = useState<{ userId: string; username: string; token: string } | null>(null)
  const [showAuth, setShowAuth]                 = useState(false)
  const [memoryEnabled, setMemoryEnabled]       = useState(false)

  // 初始化时加载用户和记忆状态
  useEffect(() => {
    const savedUser = loadUser()
    if (savedUser) {
      setUser(savedUser)
    }
    setMemoryEnabled(loadMemoryEnabled())
  }, [])

  const loadPipelines = useCallback(() => {
    return fetchPipelines()
      .then((list) => {
        setPipelines(list)
        if (!pipelineId) {
          const done = list.find(p => ['completed', 'done'].includes(p.status.toLowerCase()))
          if (done) setPipelineId(done.pipeline_id)
        }
      })
      .catch(e => console.error('获取流水线失败:', e))
  }, [pipelineId])

  const loadCompletedPipelines = useCallback(() => {
    return fetchPipelines('completed')
      .then((list) => setCompletedPipelines(list))
      .catch(e => console.error('获取已完成流水线失败:', e))
  }, [])

  const refreshPipelines = useCallback(() => {
    setPipelineLoading(true)
    Promise.all([loadPipelines(), loadCompletedPipelines()])
      .finally(() => setPipelineLoading(false))
  }, [loadPipelines, loadCompletedPipelines])

  useEffect(() => { refreshPipelines() }, []) // eslint-disable-line react-hooks/exhaustive-deps

  // 当存在 running 或 appending 状态的 pipeline 时，每 5s 静默轮询刷新 pipeline 列表
  useEffect(() => {
    const hasRunning = pipelines.some(p => p.status === 'running' || p.status === 'appending')
    if (!hasRunning) return

    const timer = setInterval(() => {
      Promise.all([loadPipelines(), loadCompletedPipelines()]).catch(() => {})
    }, 5000)

    return () => clearInterval(timer)
  }, [pipelines, loadPipelines, loadCompletedPipelines])

  // ──────────────────────────────────────────────────────
  // 对话加载：登录时从后端拉取，未登录时从 localStorage 读取
  // ──────────────────────────────────────────────────────
  const loadConversations = useCallback((token?: string) => {
    if (token) {
      fetchConversations(token)
        .then(list => {
          // 后端返回的是不含 messages 的列表，补充空 messages 用于侧栏展示
          const convs: Conversation[] = list.map(c => ({
            id:         c.id,
            pipelineId: c.pipelineId,
            title:      c.title,
            messages:   [],
            createdAt:  c.createdAt,
          }))
          setConversations(convs)
        })
        .catch(e => console.error('拉取后端对话列表失败:', e))
    } else {
      setConversations(loadAllConversations())
    }
  }, [])

  useEffect(() => {
    const savedUser = loadUser()
    loadConversations(savedUser?.token)
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const activeConv      = conversations.find(c => c.id === activeConvId) ?? null
  const hasActiveMessages = activeConv !== null && activeConv.messages.length > 0

  function handleNewConversation() {
    if (!pipelineId) return
    setActiveConvId(null)
    setPendingNew(true)
  }

  async function handleDeleteConversation(id: string) {
    if (user) {
      try {
        await deleteConversationRemote(user.token, id)
      } catch (e) {
        console.error('删除后端对话失败:', e)
      }
      setConversations(prev => prev.filter(c => c.id !== id))
    } else {
      deleteConversation(id)
      setConversations(loadAllConversations())
    }
    if (activeConvId === id) setActiveConvId(null)
  }

  const handleUpdateConversation = useCallback((updated: Conversation) => {
    if (user) {
      // 后端持久化：异步静默同步
      updateConversation(user.token, updated.id, {
        title:    updated.title,
        messages: updated.messages,
      }).catch(e => console.error('同步对话到后端失败:', e))
      setConversations(prev => {
        const idx = prev.findIndex(c => c.id === updated.id)
        if (idx >= 0) {
          const next = [...prev]
          next[idx] = updated
          return next
        }
        return prev
      })
    } else {
      saveConversation(updated)
      setConversations(loadAllConversations())
    }
  }, [user])

  const handleFirstMessage = useCallback((conv: Conversation) => {
    if (user) {
      createConversation(user.token, conv)
        .catch(e => console.error('创建后端对话失败:', e))
      setConversations(prev => [conv, ...prev])
    } else {
      saveConversation(conv)
      setConversations(loadAllConversations())
    }
    setActiveConvId(conv.id)
    setPendingNew(false)
  }, [user])

  function handleSelectConversation(id: string) {
    setActiveConvId(id)
    setPendingNew(false)
    // 登录用户：如该对话消息尚未加载，从后端补充完整消息
    if (user) {
      const conv = conversations.find(c => c.id === id)
      if (conv && conv.messages.length === 0) {
        // 懒加载消息：拉取后更新内存（不触发后端写回）
        import('./api').then(({ fetchConversation }) =>
          fetchConversation(user.token, id)
            .then(full => {
              setConversations(prev => prev.map(c => c.id === id ? { ...c, messages: full.messages } : c))
            })
            .catch(e => console.error('拉取对话消息失败:', e))
        )
      }
    }
  }

  function handleBuilt() {
    setPipelineLoading(true)
    refreshPipelines()
  }

  async function handleDeletePipeline(e: React.MouseEvent, id: string) {
    e.stopPropagation()
    if (!window.confirm('确认删除该知识库？此操作将清除 Neo4j 图数据和所有 Postgres 数据，不可恢复。')) return
    try {
      await deletePipeline(id)
      if (buildSelectedId === id) setBuildSelectedId(null)
      if (pipelineId === id) setPipelineId(null)
      refreshPipelines()
    } catch (err) {
      alert(`删除失败: ${(err as Error).message}`)
    }
  }

  function handleLogin(userId: string, username: string, token: string) {
    setUser({ userId, username, token })
    saveUser({ userId, username, token })
    setShowAuth(false)
    // 登录后切换到后端对话列表
    setActiveConvId(null)
    setPendingNew(false)
    loadConversations(token)
  }

  function handleLogout() {
    clearUser()
    setUser(null)
    setActiveConvId(null)
    setPendingNew(false)
    // 如果在后台页面则切回对话
    if (tab === 'admin') setTab('chat')
    // 退出后回退到 localStorage 对话
    setConversations(loadAllConversations())
  }

  function handleMemoryToggle(enabled: boolean) {
    setMemoryEnabled(enabled)
    saveMemoryEnabled(enabled)
  }

  const currentPipeline = pipelines.find(p => p.pipeline_id === pipelineId)
  const currentLabel    = currentPipeline?.alias || pipelineId

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100vh', background: 'var(--bg-base)', color: 'var(--text-primary)' }}>
      {/* 认证面板 */}
      {showAuth && <AuthPanel onLogin={handleLogin} />}

      {/* 顶部 Header */}
      <header style={{
        padding: '0 24px',
        background: 'var(--bg-surface)',
        borderBottom: '1px solid var(--border)',
        display: 'flex',
        alignItems: 'stretch',
        gap: 0,
        flexShrink: 0,
      }}>
        {/* Logo */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, paddingRight: 24, marginRight: 8 }}>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="var(--accent)" strokeWidth="2">
            <circle cx="12" cy="12" r="3" />
            <path d="M12 2v4M12 18v4M4.93 4.93l2.83 2.83M16.24 16.24l2.83 2.83M2 12h4M18 12h4M4.93 19.07l2.83-2.83M16.24 7.76l2.83-2.83" />
          </svg>
          <span style={{ fontSize: '0.95rem', fontWeight: 600, color: 'var(--text-primary)', whiteSpace: 'nowrap' }}>
            Graph RAG
          </span>
        </div>

        {/* Tabs */}
        <nav style={{ display: 'flex', alignItems: 'stretch', gap: 0 }}>
          {TABS.map(t => (
            <button
              key={t.key}
              onClick={() => setTab(t.key)}
              style={{
                padding: '0 20px',
                background: 'transparent',
                border: 'none',
                borderBottom: `2px solid ${tab === t.key ? 'var(--accent)' : 'transparent'}`,
                color: tab === t.key ? 'var(--text-primary)' : 'var(--text-secondary)',
                fontSize: '0.88rem',
                fontWeight: tab === t.key ? 600 : 400,
                cursor: 'pointer',
                transition: 'all 0.15s',
                height: 48,
              }}
            >
              {t.label}
            </button>
          ))}

          {/* 后台按钮 —— 仅 admin 用户可见 */}
          {user?.username === 'admin' && (
            <button
              onClick={() => setTab('admin')}
              style={{
                padding: '0 20px',
                background: 'transparent',
                border: 'none',
                borderBottom: `2px solid ${tab === 'admin' ? 'var(--accent)' : 'transparent'}`,
                color: tab === 'admin' ? 'var(--text-primary)' : 'var(--text-secondary)',
                fontSize: '0.88rem',
                fontWeight: tab === 'admin' ? 600 : 400,
                cursor: 'pointer',
                transition: 'all 0.15s',
                height: 48,
              }}
            >
              后台
            </button>
          )}
        </nav>

        {/* 右侧：用户、记忆开关、知识库标签、主题切换 */}
        <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 12 }}>
          {tab === 'chat' && currentLabel && (
            <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>
              当前：<span style={{ color: 'var(--accent)', fontWeight: 500 }}>{currentLabel}</span>
            </span>
          )}

          {/* 记忆开关（仅登录用户可见） */}
          {user && (
            <MemoryToggle enabled={memoryEnabled} onToggle={handleMemoryToggle} />
          )}

          {/* 用户登录状态 */}
          {user ? (
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
                {user.username}
              </span>
              <button
                onClick={handleLogout}
                style={{
                  padding: '4px 8px',
                  background: 'transparent',
                  border: '1px solid var(--border)',
                  borderRadius: 4,
                  fontSize: '0.75rem',
                  color: 'var(--text-muted)',
                  cursor: 'pointer',
                }}
              >
                退出
              </button>
            </div>
          ) : (
            <button
              onClick={() => setShowAuth(true)}
              style={{
                padding: '6px 12px',
                background: 'var(--accent)',
                color: 'white',
                border: 'none',
                borderRadius: 6,
                fontSize: '0.8rem',
                cursor: 'pointer',
              }}
            >
              登录
            </button>
          )}

          {/* 主题切换按钮 */}
          <ThemeToggle />
        </div>
      </header>

      {/* Tab 内容区 */}
      <div style={{ flex: 1, overflow: 'hidden', position: 'relative' }}>

        {/* ── 对话 Tab ── */}
        <div style={{ display: tab === 'chat' ? 'flex' : 'none', height: '100%', position: 'relative' }}>
          <Sidebar
            conversations={
              // 登录用户：后端已按 user_id 隔离，无需再按 pipelineId 过滤（避免重新登录后对话消失）
              // 未登录用户：localStorage 不跨用户隔离，按 pipelineId 过滤以匹配当前知识库
              user
                ? conversations
                : conversations.filter(c => !pipelineId || c.pipelineId === pipelineId)
            }
            activeId={activeConvId}
            onSelect={handleSelectConversation}
            onNew={handleNewConversation}
            onDelete={handleDeleteConversation}
            width={sidebarWidth}
            onWidthChange={setSidebarWidth}
          />
          <ChatPanel
            conversation={pendingNew ? null : activeConv}
            pipelineId={pipelineId}
            onUpdate={handleUpdateConversation}
            pendingNew={pendingNew}
            onFirstMessage={handleFirstMessage}
            user={user}
            memoryEnabled={memoryEnabled}
          />
          <KnowledgeDrawer
            pipelines={completedPipelines}
            selectedId={pipelineId}
            onSelect={setPipelineId}
            disabled={hasActiveMessages}
            loading={pipelineLoading}
            onRefresh={refreshPipelines}
          />
        </div>

        {/* ── 记忆 Tab ── */}
        {tab === 'memory' && (
          <div style={{ height: '100%', background: 'var(--bg-base)' }}>
            <MemoryViewer user={user} />
          </div>
        )}

        {/* ── 后台 Tab（仅 admin 可进入） ── */}
        {tab === 'admin' && user?.username === 'admin' && (
          <div style={{ display: 'flex', flexDirection: 'column', height: '100%', background: 'var(--bg-base)' }}>
            {/* 后台子标签导航 */}
            <div style={{
              display: 'flex',
              alignItems: 'center',
              gap: 0,
              borderBottom: '1px solid var(--border)',
              background: 'var(--bg-surface)',
              paddingLeft: 24,
              flexShrink: 0,
            }}>
              {([
                { key: 'build' as AdminSubTab, label: '构建' },
                { key: 'logs'  as AdminSubTab, label: '日志' },
                { key: 'users' as AdminSubTab, label: '用户' },
              ]).map(t => (
                <button
                  key={t.key}
                  onClick={() => setAdminSubTab(t.key)}
                  style={{
                    padding: '0 18px',
                    background: 'transparent',
                    border: 'none',
                    borderBottom: `2px solid ${adminSubTab === t.key ? 'var(--accent)' : 'transparent'}`,
                    color: adminSubTab === t.key ? 'var(--text-primary)' : 'var(--text-secondary)',
                    fontSize: '0.84rem',
                    fontWeight: adminSubTab === t.key ? 600 : 400,
                    cursor: 'pointer',
                    transition: 'all 0.15s',
                    height: 40,
                  }}
                >
                  {t.label}
                </button>
              ))}
            </div>

            {/* 后台子标签内容 */}
            <div style={{ flex: 1, overflow: 'hidden' }}>
              {/* 构建面板 —— 左右双栏（整合原图谱页功能） */}
              {adminSubTab === 'build' && (
                <div style={{ display: 'flex', height: '100%' }}>
                  {/* 左侧：知识库列表 + 详情 */}
                  <div style={{
                    width: 280,
                    borderRight: '1px solid var(--border)',
                    display: 'flex',
                    flexDirection: 'column',
                    background: 'var(--bg-surface)',
                    flexShrink: 0,
                  }}>
                    {/* 新建按钮 */}
                    <div style={{
                      padding: '10px 14px',
                      borderBottom: '1px solid var(--border)',
                    }}>
                      <button
                        onClick={() => setBuildSelectedId(null)}
                        style={{
                          width: '100%',
                          padding: '8px 0',
                          borderRadius: 6,
                          border: buildSelectedId === null
                            ? '2px solid var(--accent)'
                            : '1px dashed var(--border)',
                          background: buildSelectedId === null ? 'var(--accent-muted)' : 'transparent',
                          color: buildSelectedId === null ? 'var(--accent-text)' : 'var(--text-secondary)',
                          cursor: 'pointer',
                          fontSize: 13,
                          fontWeight: 600,
                          transition: 'all 0.15s',
                        }}
                      >
                        + 新建知识库
                      </button>
                    </div>

                    {/* 知识库列表标题 */}
                    <div style={{
                      padding: '8px 14px',
                      fontSize: 11,
                      color: 'var(--text-muted)',
                      fontWeight: 500,
                      textTransform: 'uppercase',
                      letterSpacing: '0.04em',
                      borderBottom: '1px solid var(--border)',
                    }}>
                      已有知识库
                    </div>

                    {/* 知识库列表 — 未选中时占满，选中时占上半 */}
                    <div style={{
                      flex: 1,
                      minHeight: 0,
                      overflowY: 'auto',
                    }}>
                      {completedPipelines.length === 0 && (
                        <div style={{ padding: '16px 14px', color: 'var(--text-muted)', fontSize: 13 }}>
                          暂无已完成的知识库
                        </div>
                      )}
                      {completedPipelines.map(p => {
                        const active = buildSelectedId === p.pipeline_id
                        const filesArr = Array.isArray(p.files) ? p.files : []
                        const fileCount = filesArr.filter(f => f.status === 'done').length || p.batch_count || 0
                        return (
                          <div
                            key={p.pipeline_id}
                            onClick={() => { setBuildSelectedId(p.pipeline_id); setBuildRightTab('append') }}
                            style={{
                              padding: '10px 14px',
                              cursor: 'pointer',
                              background: active ? 'var(--bg-raised)' : 'transparent',
                              borderLeft: `3px solid ${active ? 'var(--accent)' : 'transparent'}`,
                              transition: 'all 0.1s',
                              display: 'flex',
                              alignItems: 'flex-start',
                              justifyContent: 'space-between',
                              gap: 6,
                            }}
                          >
                            <div style={{ minWidth: 0, flex: 1 }}>
                              <div style={{
                                fontSize: 13, color: 'var(--text-primary)', fontWeight: 500,
                                overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                              }}>
                                {p.alias || p.pipeline_id}
                              </div>
                              <div style={{
                                display: 'flex', alignItems: 'center', gap: 6, marginTop: 3,
                              }}>
                                {p.alias && (
                                  <span style={{
                                    fontSize: 11, color: 'var(--text-dim)', fontFamily: 'monospace',
                                  }}>
                                    {p.pipeline_id}
                                  </span>
                                )}
                                {fileCount > 0 && (
                                  <span style={{
                                    fontSize: 10, padding: '1px 5px', borderRadius: 3,
                                    background: 'var(--bg-base)', color: 'var(--text-secondary)',
                                    fontWeight: 500, marginLeft: 'auto',
                                  }}>
                                    {fileCount} 文件
                                  </span>
                                )}
                              </div>
                            </div>
                            <button
                              onClick={(e) => handleDeletePipeline(e, p.pipeline_id)}
                              title="删除知识库"
                              style={{
                                flexShrink: 0,
                                background: 'transparent',
                                border: 'none',
                                cursor: 'pointer',
                                color: 'var(--text-muted)',
                                fontSize: 14,
                                padding: '0 2px',
                                lineHeight: 1,
                              }}
                              onMouseEnter={e => (e.currentTarget.style.color = 'var(--danger)')}
                              onMouseLeave={e => (e.currentTarget.style.color = 'var(--text-muted)')}
                            >
                              ✕
                            </button>
                          </div>
                        )
                      })}
                    </div>

                    {/* 选中知识库时底部显示详情 — 占下半 */}
                    {buildSelectedId && (
                      <div style={{
                        borderTop: '1px solid var(--border)',
                        flex: 1,
                        minHeight: 0,
                        overflow: 'hidden',
                        display: 'flex',
                        flexDirection: 'column',
                      }}>
                        <PipelineDetail pipelineId={buildSelectedId} />
                      </div>
                    )}
                  </div>

                  {/* 右侧：表单区 / 图谱预览 */}
                  <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
                    {buildSelectedId ? (
                      <>
                        {/* 右侧子标签导航 */}
                        <div style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: 0,
                          borderBottom: '1px solid var(--border)',
                          background: 'var(--bg-surface)',
                          paddingLeft: 16,
                          flexShrink: 0,
                        }}>
                          {([
                            { key: 'append' as BuildRightTab, label: '追加文件' },
                            { key: 'graph'  as BuildRightTab, label: '图谱预览' },
                          ]).map(t => (
                            <button
                              key={t.key}
                              onClick={() => setBuildRightTab(t.key)}
                              style={{
                                padding: '0 16px',
                                background: 'transparent',
                                border: 'none',
                                borderBottom: `2px solid ${buildRightTab === t.key ? 'var(--accent)' : 'transparent'}`,
                                color: buildRightTab === t.key ? 'var(--text-primary)' : 'var(--text-secondary)',
                                fontSize: '0.82rem',
                                fontWeight: buildRightTab === t.key ? 600 : 400,
                                cursor: 'pointer',
                                transition: 'all 0.15s',
                                height: 36,
                              }}
                            >
                              {t.label}
                            </button>
                          ))}
                        </div>

                        {/* 右侧内容 */}
                        {buildRightTab === 'append' ? (
                          <div style={{ flex: 1, overflowY: 'auto', padding: '32px 40px' }}>
                            <PipelineBuilder
                              key={buildSelectedId}
                              mode="append"
                              pipelineId={buildSelectedId}
                              onBuilt={handleBuilt}
                            />
                          </div>
                        ) : (
                          <div style={{ flex: 1, overflow: 'hidden' }}>
                            <GraphViewer pipelineId={buildSelectedId} />
                          </div>
                        )}
                      </>
                    ) : (
                      <div style={{ flex: 1, overflowY: 'auto', padding: '32px 40px' }}>
                        <PipelineBuilder
                          key="__create__"
                          mode="create"
                          onBuilt={handleBuilt}
                        />
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* 日志面板 */}
              {adminSubTab === 'logs' && (
                <div style={{ height: '100%', background: 'var(--bg-base)' }}>
                  <LogViewer pipelines={pipelines} onStatusChange={refreshPipelines} />
                </div>
              )}

              {/* 用户管理面板 */}
              {adminSubTab === 'users' && user && (
                <div style={{ height: '100%', background: 'var(--bg-base)' }}>
                  <UserManagementPanel token={user.token} currentUserId={user.userId} />
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
