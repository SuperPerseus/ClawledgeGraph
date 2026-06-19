import type { Conversation } from './types'

const STORAGE_KEY = 'conversations'
const USER_KEY = 'graph_rag_user'
const MEMORY_ENABLED_KEY = 'graph_rag_memory_enabled'

// ===== 对话相关（仅供未登录用户使用，登录后由后端 API 管理）=====

function readAll(): Conversation[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    return raw ? JSON.parse(raw) : []
  } catch {
    return []
  }
}

function writeAll(convs: Conversation[]): void {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(convs))
}

export function loadAllConversations(): Conversation[] {
  return readAll().sort((a, b) => b.createdAt - a.createdAt)
}

export function saveConversation(conv: Conversation): void {
  const all = readAll()
  const idx = all.findIndex((c) => c.id === conv.id)
  if (idx >= 0) {
    all[idx] = conv
  } else {
    all.push(conv)
  }
  writeAll(all)
}

export function deleteConversation(id: string): void {
  writeAll(readAll().filter((c) => c.id !== id))
}

// ===== 用户相关 =====

export interface UserState {
  userId: string
  username: string
  token: string
}

export function loadUser(): UserState | null {
  try {
    const raw = localStorage.getItem(USER_KEY)
    return raw ? JSON.parse(raw) : null
  } catch {
    return null
  }
}

export function saveUser(user: UserState): void {
  localStorage.setItem(USER_KEY, JSON.stringify(user))
}

export function clearUser(): void {
  localStorage.removeItem(USER_KEY)
}

// ===== 记忆状态相关 =====

export function loadMemoryEnabled(): boolean {
  try {
    const raw = localStorage.getItem(MEMORY_ENABLED_KEY)
    return raw ? JSON.parse(raw) : false
  } catch {
    return false
  }
}

export function saveMemoryEnabled(enabled: boolean): void {
  localStorage.setItem(MEMORY_ENABLED_KEY, JSON.stringify(enabled))
}
