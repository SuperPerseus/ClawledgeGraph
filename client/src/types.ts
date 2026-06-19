export interface Pipeline {
  pipeline_id: string
  alias?: string | null
  status: string
  embedding_model: string
  vector_dim: number | null
  similarity_threshold: number | null
  batch_count?: number
  files?: PipelineFileInfo[]
  created_at: string
  updated_at: string | null
}

export interface PipelineFileInfo {
  batch_id: string
  content_hash: string
  source_type: string
  source_name?: string
  status: string
  error_msg?: string
  created_at: string
}

export interface GraphNode {
  id: string
  label: string
  entity_type: string
}

export interface GraphEdge {
  id: string
  source: string
  target: string
  label: string
  confidence: number
}

export interface GraphData {
  nodes: GraphNode[]
  edges: GraphEdge[]
}

export interface BuildRequest {
  source_type: 'file' | 'text' | 'csv' | 'txt' | 'json'
  file_name?: string
  text?: string
  alias?: string
}

export interface BuildResponse {
  pipeline_id: string
  status: string
}

export interface AppendRequest {
  source_type: 'file' | 'text' | 'csv' | 'txt' | 'json'
  file_name?: string
  text?: string
}

export interface AppendResponse {
  pipeline_id: string
  batch_id: string
  status: string
}

export interface Message {
  role: 'user' | 'assistant'
  content: string
}

export interface Conversation {
  id: string
  pipelineId: string
  title: string
  messages: Message[]
  createdAt: number
}

export interface AskResponse {
  answer: string
  error?: string
}

export interface UserMemory {
  id: string
  head: string
  head_type: string
  relation: string
  tail: string
  tail_type: string
  confidence: number
}

export interface PipelineStats {
  entity_count: number
  relation_count: number
  triple_count: number
}
