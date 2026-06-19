import type { Pipeline, Message, GraphData, BuildRequest, BuildResponse, AppendRequest, AppendResponse, PipelineFileInfo, PipelineStats, UserMemory, Conversation } from './types'

const BASE = ''

export async function fetchPipelines(status?: string): Promise<Pipeline[]> {
  const url = status ? `${BASE}/api/pipelines?status=${encodeURIComponent(status)}` : `${BASE}/api/pipelines`
  const res = await fetch(url)
  if (!res.ok) throw new Error(`获取流水线失败: ${res.status}`)
  return res.json()
}

/**
 * 流式问答：返回一个 AsyncGenerator，每次 yield 一个文本片段。
 * 遇到 [DONE] 或流结束时自动终止，遇到 error 字段时抛出错误。
 */
export async function* askQuestionStream(
  pipelineId: string,
  question: string,
  history: Message[],
  token?: string,
  includePersonal?: boolean,
): AsyncGenerator<string> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  if (token) {
    headers['Authorization'] = `Bearer ${token}`
  }

  const res = await fetch(`${BASE}/api/qa/ask/stream`, {
    method: 'POST',
    headers,
    body: JSON.stringify({
      pipeline_id: pipelineId,
      question,
      history,
      include_personal: includePersonal || false,
    }),
  })

  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: `请求失败: ${res.status}` }))
    throw new Error(err.error || `请求失败: ${res.status}`)
  }

  const reader = res.body!.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  while (true) {
    const { done, value } = await reader.read()
    if (done) break

    buffer += decoder.decode(value, { stream: true })

    // 按 SSE 换行切分事件，每条事件以 \n\n 结尾
    const parts = buffer.split('\n\n')
    buffer = parts.pop() ?? ''   // 最后一段可能不完整，保留到下次

    for (const part of parts) {
      const line = part.trim()
      if (!line.startsWith('data:')) continue

      const raw = line.slice('data:'.length).trim()
      if (raw === '[DONE]') return

      const parsed = JSON.parse(raw)
      if (parsed.error) throw new Error(parsed.error)
      if (parsed.chunk) yield parsed.chunk as string
    }
  }
}

export async function fetchDatasets(): Promise<string[]> {
  const res = await fetch(`${BASE}/api/datasets`)
  if (!res.ok) throw new Error(`获取数据集列表失败: ${res.status}`)
  return res.json()
}

export async function buildPipeline(req: BuildRequest): Promise<BuildResponse> {
  const res = await fetch(`${BASE}/api/pipelines/build`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: `请求失败: ${res.status}` }))
    throw new Error(err.error || `请求失败: ${res.status}`)
  }
  return res.json()
}

export async function appendToPipeline(pipelineId: string, req: AppendRequest): Promise<AppendResponse> {
  const res = await fetch(`${BASE}/api/pipelines/${pipelineId}/append`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: `请求失败: ${res.status}` }))
    throw new Error(err.error || `请求失败: ${res.status}`)
  }
  return res.json()
}

export async function fetchPipelineFiles(pipelineId: string): Promise<PipelineFileInfo[]> {
  const res = await fetch(`${BASE}/api/pipelines/${pipelineId}/files`)
  if (!res.ok) throw new Error(`获取文件列表失败: ${res.status}`)
  const data = await res.json()
  return data.files as PipelineFileInfo[]
}

export async function fetchPipelineStats(pipelineId: string): Promise<PipelineStats> {
  const res = await fetch(`${BASE}/api/pipelines/${pipelineId}/stats`)
  if (!res.ok) throw new Error(`获取统计信息失败: ${res.status}`)
  return res.json()
}

export async function fetchGraph(pipelineId: string): Promise<GraphData> {
  const res = await fetch(`${BASE}/api/pipelines/${pipelineId}/graph`)
  if (!res.ok) throw new Error(`获取图数据失败: ${res.status}`)
  return res.json()
}

export async function fetchLogs(pipelineId: string, batchId?: string): Promise<string> {
  const url = batchId
    ? `${BASE}/api/pipelines/${pipelineId}/logs?batch_id=${encodeURIComponent(batchId)}`
    : `${BASE}/api/pipelines/${pipelineId}/logs`
  const res = await fetch(url)
  if (!res.ok) throw new Error(`获取日志失败: ${res.status}`)
  return res.text()
}

export async function fetchLogsList(): Promise<string[]> {
  const res = await fetch(`${BASE}/api/logs`)
  if (!res.ok) throw new Error(`获取日志列表失败: ${res.status}`)
  const data = await res.json()
  return data.pipeline_ids as string[]
}

export async function deleteLog(pipelineId: string): Promise<void> {
  const res = await fetch(`${BASE}/api/pipelines/${pipelineId}/logs`, { method: 'DELETE' })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: `请求失败: ${res.status}` }))
    throw new Error(err.error || `删除日志失败: ${res.status}`)
  }
}

export async function deletePipeline(pipelineId: string): Promise<void> {
  const res = await fetch(`${BASE}/api/pipelines/${pipelineId}`, { method: 'DELETE' })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: `请求失败: ${res.status}` }))
    throw new Error(err.error || `删除失败: ${res.status}`)
  }
}

export async function fetchMemories(token: string): Promise<UserMemory[]> {
  const res = await fetch(`${BASE}/api/memory/memories`, {
    headers: { Authorization: `Bearer ${token}` },
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: `请求失败: ${res.status}` }))
    throw new Error(err.error || `获取记忆失败: ${res.status}`)
  }
  const data = await res.json()
  return data.memories as UserMemory[]
}

export async function deleteMemory(token: string, memoryId: string): Promise<void> {
  const res = await fetch(`${BASE}/api/memory/memories/${memoryId}`, {
    method: 'DELETE',
    headers: { Authorization: `Bearer ${token}` },
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: `请求失败: ${res.status}` }))
    throw new Error(err.error || `删除记忆失败: ${res.status}`)
  }
}

// ===== 对话历史 API（后端持久化，需登录）=====

/** 拉取当前用户的全部对话元数据列表（不含消息体） */
export async function fetchConversations(token: string): Promise<Omit<Conversation, 'messages'>[]> {
  const res = await fetch(`${BASE}/api/conversations`, {
    headers: { Authorization: `Bearer ${token}` },
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: `请求失败: ${res.status}` }))
    throw new Error(err.error || `获取对话列表失败: ${res.status}`)
  }
  const data = await res.json()
  // 后端返回 snake_case，转换为前端 camelCase
  return (data.conversations as any[]).map(c => ({
    id:         c.id as string,
    pipelineId: c.pipeline_id as string,
    title:      c.title as string,
    createdAt:  c.created_at as number,
  }))
}

/** 获取单个对话及完整消息列表 */
export async function fetchConversation(token: string, id: string): Promise<Conversation> {
  const res = await fetch(`${BASE}/api/conversations/${id}`, {
    headers: { Authorization: `Bearer ${token}` },
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: `请求失败: ${res.status}` }))
    throw new Error(err.error || `获取对话失败: ${res.status}`)
  }
  const c = await res.json()
  // 后端返回 snake_case，转换为前端 camelCase
  return {
    id:         c.id as string,
    pipelineId: c.pipeline_id as string,
    title:      c.title as string,
    createdAt:  c.created_at as number,
    messages:   c.messages ?? [],
  }
}

/** 创建新对话（含初始消息），id 由前端生成 */
export async function createConversation(token: string, conv: Conversation): Promise<Conversation> {
  const res = await fetch(`${BASE}/api/conversations`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
    body: JSON.stringify({
      id:          conv.id,
      pipeline_id: conv.pipelineId,
      title:       conv.title,
      created_at:  conv.createdAt,
      messages:    conv.messages,
    }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: `请求失败: ${res.status}` }))
    throw new Error(err.error || `创建对话失败: ${res.status}`)
  }
  return res.json()
}

/** 更新对话（标题和/或消息列表全量覆盖） */
export async function updateConversation(
  token: string,
  id: string,
  patch: { title?: string; messages?: Message[] },
): Promise<void> {
  const res = await fetch(`${BASE}/api/conversations/${id}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
    body: JSON.stringify(patch),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: `请求失败: ${res.status}` }))
    throw new Error(err.error || `更新对话失败: ${res.status}`)
  }
}

/** 删除对话 */
export async function deleteConversationRemote(token: string, id: string): Promise<void> {
  const res = await fetch(`${BASE}/api/conversations/${id}`, {
    method: 'DELETE',
    headers: { Authorization: `Bearer ${token}` },
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: `请求失败: ${res.status}` }))
    throw new Error(err.error || `删除对话失败: ${res.status}`)
  }
}

// ===== 用户认证 API =====

export interface AuthResult {
  user_id: string
  username: string
  token: string
}

/** 登录或注册（mode: 'login' | 'register'） */
export async function authUser(
  mode: 'login' | 'register',
  username: string,
  password: string,
): Promise<AuthResult> {
  const endpoint = mode === 'login' ? '/api/auth/login' : '/api/auth/register'
  const res = await fetch(`${BASE}${endpoint}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  })
  const data = await res.json()
  if (!res.ok) throw new Error(data.error || '操作失败')
  return data as AuthResult
}

// ===== 记忆触发 API =====

export interface MemoryTriggerResult {
  forgotten: number
  updated: number
  added: number
  final_count: number
}

// ===== 管理员 API =====

export interface AdminUser {
  user_id: string
  username: string
  neo4j_label: string
  created_at: string
  is_active: boolean
}

/** 列出全部用户（仅管理员） */
export async function fetchAllUsers(token: string): Promise<AdminUser[]> {
  const res = await fetch(`${BASE}/api/admin/users`, {
    headers: { Authorization: `Bearer ${token}` },
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: `请求失败: ${res.status}` }))
    throw new Error(err.error || `获取用户列表失败: ${res.status}`)
  }
  const data = await res.json()
  return data.users as AdminUser[]
}

/** 删除指定用户及其全部数据（仅管理员） */
export async function deleteUser(token: string, userId: string): Promise<void> {
  const res = await fetch(`${BASE}/api/admin/users/${userId}`, {
    method: 'DELETE',
    headers: { Authorization: `Bearer ${token}` },
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: `请求失败: ${res.status}` }))
    throw new Error(err.error || `删除用户失败: ${res.status}`)
  }
}

/** 触发记忆整合 */
export async function triggerMemory(
  token: string,
  dialogue: string,
): Promise<MemoryTriggerResult> {
  const res = await fetch(`${BASE}/api/memory/trigger`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({ dialogue }),
  })
  const data = await res.json()
  if (!res.ok || !data.success) throw new Error(data.error || '记忆操作失败')
  return { forgotten: data.forgotten, updated: data.updated, added: data.added, final_count: data.final_count }
}
