import { useState, useEffect, useRef } from 'react'
import type { Conversation, Message } from '../types'
import { askQuestionStream } from '../api'
import MessageBubble from './MessageBubble'
import MemoryTriggerButton from './MemoryTriggerButton'

interface Props {
  conversation: Conversation | null
  pipelineId: string | null
  onUpdate: (conv: Conversation) => void
  pendingNew?: boolean
  onFirstMessage?: (conv: Conversation) => void
  user?: { userId: string; username: string; token: string } | null
  memoryEnabled?: boolean
}

export default function ChatPanel({
  conversation, pipelineId, onUpdate, pendingNew, onFirstMessage, user, memoryEnabled,
}: Props) {
  const [input, setInput]     = useState('')
  const [loading, setLoading] = useState(false)
  const listRef = useRef<HTMLDivElement>(null)

  useEffect(() => { setInput('') }, [conversation?.id, pendingNew])

  useEffect(() => {
    if (listRef.current) {
      listRef.current.scrollTop = listRef.current.scrollHeight
    }
  }, [conversation?.messages.length, loading])

  async function handleSend() {
    if (!pipelineId || !input.trim() || loading) return

    const text = input.trim()
    setInput('')
    setLoading(true)

    // 处理全新对话（pendingNew）场景
    if (pendingNew && onFirstMessage) {
      const newConv: Conversation = {
        id: crypto.randomUUID(),
        pipelineId,
        title: text.slice(0, 20),
        messages: [{ role: 'user', content: text }],
        createdAt: Date.now(),
      }
      onFirstMessage(newConv)

      // 先插入一条空 assistant 消息占位，流式追加内容
      const assistantMsg: Message = { role: 'assistant', content: '' }
      let streamingConv = { ...newConv, messages: [...newConv.messages, assistantMsg] }
      onUpdate(streamingConv)

      try {
        const stream = askQuestionStream(pipelineId, text, [], user?.token, memoryEnabled)
        for await (const chunk of stream) {
          const last = streamingConv.messages[streamingConv.messages.length - 1]
          const updatedMsg: Message = { role: 'assistant', content: last.content + chunk }
          streamingConv = { ...streamingConv, messages: [...streamingConv.messages.slice(0, -1), updatedMsg] }
          onUpdate(streamingConv)
        }
      } catch (e: unknown) {
        const errMsg = e instanceof Error ? e.message : '请求失败'
        const last = streamingConv.messages[streamingConv.messages.length - 1]
        const errMsgObj: Message = { role: 'assistant', content: last.content || `[错误] ${errMsg}` }
        onUpdate({ ...streamingConv, messages: [...streamingConv.messages.slice(0, -1), errMsgObj] })
      } finally {
        setLoading(false)
      }
      return
    }

    if (!conversation) return

    const userMsg: Message = { role: 'user', content: text }
    const baseConv: Conversation = {
      ...conversation,
      messages: [...conversation.messages, userMsg],
      title: conversation.messages.length === 0 ? text.slice(0, 20) : conversation.title,
    }
    // 先插入空 assistant 消息占位
    const assistantMsg: Message = { role: 'assistant', content: '' }
    let streamingConv = { ...baseConv, messages: [...baseConv.messages, assistantMsg] }
    onUpdate(streamingConv)

    try {
      const stream = askQuestionStream(pipelineId, text, conversation.messages, user?.token, memoryEnabled)
      for await (const chunk of stream) {
        const last = streamingConv.messages[streamingConv.messages.length - 1]
        const updatedMsg: Message = { role: 'assistant', content: last.content + chunk }
        streamingConv = { ...streamingConv, messages: [...streamingConv.messages.slice(0, -1), updatedMsg] }
        onUpdate(streamingConv)
      }
    } catch (e: unknown) {
      const errMsg = e instanceof Error ? e.message : '请求失败'
      const last = streamingConv.messages[streamingConv.messages.length - 1]
      const errMsgObj: Message = { role: 'assistant', content: last.content || `[错误] ${errMsg}` }
      onUpdate({ ...streamingConv, messages: [...streamingConv.messages.slice(0, -1), errMsgObj] })
    } finally {
      setLoading(false)
    }
  }

  function handleKeyDown(e: React.KeyboardEvent) {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); handleSend() }
  }

  // 未登录：直接拦截，禁止任何提问
  if (!user) {
    return (
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 12, color: 'var(--text-secondary)' }}>
        <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" opacity={0.4}>
          <circle cx="12" cy="8" r="4" />
          <path d="M4 20c0-4 3.6-7 8-7s8 3 8 7" />
        </svg>
        <span style={{ fontSize: '1rem' }}>请先登录后再开始提问</span>
      </div>
    )
  }

  if (!pendingNew && (!conversation || !pipelineId)) {
    return (
      <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--text-secondary)', fontSize: '1rem' }}>
        {!pipelineId ? '请先在右侧选择一个知识库' : '选择或新建一个对话开始提问'}
      </div>
    )
  }

  const messages = conversation?.messages ?? []

  return (
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden', background: 'var(--bg-base)' }}>
      <div ref={listRef} style={{ flex: 1, overflowY: 'auto', padding: '24px 32px' }}>
        {messages.length === 0 && (
          <div style={{ color: 'var(--text-secondary)', textAlign: 'center', marginTop: 80, fontSize: '0.95rem' }}>
            开始提问吧
          </div>
        )}
        {messages.map((msg, i) => <MessageBubble key={i} message={msg} />)}
        {loading && messages[messages.length - 1]?.content === '' && (
          <div style={{ display: 'flex', marginBottom: 12 }}>
            <div style={{
              padding: '10px 14px', borderRadius: 12,
              background: 'var(--msg-ai-bg)', color: 'var(--text-muted)',
              fontSize: '0.9rem', borderBottomLeftRadius: 2,
            }}>
              思考中...
            </div>
          </div>
        )}
      </div>

      {/* 进行记忆按钮区域 */}
      {user && memoryEnabled && conversation && conversation.messages.length > 0 && (
        <div style={{
          padding: '8px 32px',
          borderTop: '1px solid var(--border)',
          background: 'var(--bg-base)',
          display: 'flex',
          justifyContent: 'flex-end',
        }}
        >
          <MemoryTriggerButton
            dialogue={conversation.messages.map(m => `${m.role}: ${m.content}`).join('\n')}
            token={user.token}
          />
        </div>
      )}

      <div style={{
        padding: '12px 32px 16px', borderTop: '1px solid var(--border)',
        display: 'flex', gap: 10, alignItems: 'flex-end',
        background: 'var(--bg-base)',
      }}>
        <textarea
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="输入问题，Enter 发送，Shift+Enter 换行"
          disabled={loading}
          rows={1}
          style={{
            flex: 1, background: 'var(--bg-input)',
            border: '1px solid var(--border)', color: 'var(--text-primary)',
            padding: '10px 14px', borderRadius: 10,
            fontSize: '0.9rem', resize: 'none',
            outline: 'none', fontFamily: 'inherit', lineHeight: 1.5,
          }}
        />
        <button
          onClick={handleSend}
          disabled={loading || !input.trim()}
          style={{
            background: loading || !input.trim() ? 'var(--bg-raised)' : 'var(--accent)',
            border: 'none', color: loading || !input.trim() ? 'var(--text-muted)' : '#fff',
            padding: '10px 20px', borderRadius: 10,
            cursor: loading || !input.trim() ? 'not-allowed' : 'pointer',
            fontSize: '0.9rem', fontWeight: 600,
            whiteSpace: 'nowrap',
          }}
        >
          发送
        </button>
      </div>
    </div>
  )
}
