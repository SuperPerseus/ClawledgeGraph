import { useEffect, useState } from 'react'
import type { BuildRequest, AppendRequest } from '../types'
import { fetchDatasets, buildPipeline, appendToPipeline } from '../api'

interface Props {
  /** 模式：create=新建知识库，append=向已有知识库追加 */
  mode?: 'create' | 'append'
  /** 追加模式下的目标知识库 ID */
  pipelineId?: string
  /** 构建/追加成功后的回调 */
  onBuilt?: (pipelineId: string) => void
  /** 追加模式下关闭面板的回调 */
  onClose?: () => void
}

type SourceTab = 'file' | 'text'

export default function PipelineBuilder({ mode = 'create', pipelineId, onBuilt, onClose }: Props) {
  const [tab, setTab]                 = useState<SourceTab>('file')
  const [datasets, setDatasets]       = useState<string[]>([])
  const [selectedFile, setSelectedFile] = useState<string | null>(null)
  const [textContent, setTextContent] = useState('')
  const [alias, setAlias]             = useState('')
  const [submitting, setSubmitting]   = useState(false)
  const [result, setResult]           = useState<{ pipeline_id: string; batch_id?: string; status: string } | null>(null)
  const [error, setError]             = useState<string | null>(null)

  const isAppend = mode === 'append'

  useEffect(() => {
    fetchDatasets().then(setDatasets).catch(() => setDatasets([]))
  }, [])

  // 切换目标知识库时清空结果
  useEffect(() => {
    setResult(null)
    setError(null)
  }, [pipelineId])

  const handleSubmit = async () => {
    setError(null)
    setResult(null)

    if (tab === 'file' && !selectedFile) { setError('请选择一个数据集文件'); return }
    if (tab === 'text' && !textContent.trim()) { setError('请输入文本内容'); return }

    setSubmitting(true)
    try {
      if (isAppend && pipelineId) {
        // 追加模式
        const req: AppendRequest = {
          source_type: tab === 'text' ? 'text' : 'file',
          ...(tab === 'file' ? { file_name: selectedFile! } : { text: textContent.trim() }),
        }
        const res = await appendToPipeline(pipelineId, req)
        setResult({ pipeline_id: res.pipeline_id, batch_id: res.batch_id, status: res.status })
        onBuilt?.(res.pipeline_id)
      } else {
        // 新建模式
        const req: BuildRequest = {
          source_type: tab === 'text' ? 'text' : 'file',
          ...(tab === 'file' ? { file_name: selectedFile! } : { text: textContent.trim() }),
          ...(alias.trim() ? { alias: alias.trim() } : {}),
        }
        const res = await buildPipeline(req)
        setResult({ pipeline_id: res.pipeline_id, status: res.status })
        onBuilt?.(res.pipeline_id)
      }
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : '提交失败')
    } finally {
      setSubmitting(false)
    }
  }

  const inputStyle: React.CSSProperties = {
    width: '100%',
    background: 'var(--bg-input)',
    border: '1px solid var(--border)',
    borderRadius: 6,
    color: 'var(--text-primary)',
    padding: '8px 10px',
    fontSize: 13,
    boxSizing: 'border-box',
    outline: 'none',
  }

  return (
    <div style={{
      color: 'var(--text-primary)',
      fontFamily: 'inherit',
    }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 20 }}>
        <h2 style={{ fontSize: 17, fontWeight: 600, margin: 0, color: 'var(--text-primary)' }}>
          {isAppend ? '追加文件' : '新建知识库'}
        </h2>
        {isAppend && onClose && (
          <button
            onClick={onClose}
            style={{
              background: 'none',
              border: 'none',
              color: 'var(--text-muted)',
              cursor: 'pointer',
              fontSize: 18,
              padding: '2px 6px',
            }}
          >
            ✕
          </button>
        )}
      </div>

      {/* 数据来源 Tabs */}
      <div style={{ marginBottom: 16 }}>
        <div style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 8 }}>数据来源</div>
        <div style={{ display: 'flex', gap: 8 }}>
          {(['file', 'text'] as SourceTab[]).map(t => (
            <button
              key={t}
              onClick={() => setTab(t)}
              style={{
                padding: '6px 18px',
                borderRadius: 6,
                border: 'none',
                cursor: 'pointer',
                fontSize: 13,
                background: tab === t ? 'var(--accent)' : 'var(--bg-raised)',
                color: tab === t ? '#fff' : 'var(--text-secondary)',
                transition: 'all 0.15s',
              }}
            >
              {t === 'file' ? '选择数据集文件' : '输入文本'}
            </button>
          ))}
        </div>
      </div>

      {/* 文件选择 */}
      {tab === 'file' && (
        <div style={{ marginBottom: 16 }}>
          {datasets.length === 0 ? (
            <div style={{ color: 'var(--text-muted)', fontSize: 13, padding: '12px 0' }}>
              dataset 目录下暂无文件
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
              {datasets.map(f => (
                <div
                  key={f}
                  onClick={() => setSelectedFile(f)}
                  style={{
                    padding: '8px 12px',
                    borderRadius: 6,
                    cursor: 'pointer',
                    fontSize: 13,
                    background: selectedFile === f ? 'var(--accent-muted)' : 'var(--bg-raised)',
                    border: `1px solid ${selectedFile === f ? 'var(--accent)' : 'var(--border)'}`,
                    color: selectedFile === f ? 'var(--accent-text)' : 'var(--text-primary)',
                    transition: 'all 0.12s',
                  }}
                >
                  {f}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* 文本输入 */}
      {tab === 'text' && (
        <div style={{ marginBottom: 16 }}>
          <textarea
            value={textContent}
            onChange={e => setTextContent(e.target.value)}
            placeholder="在此粘贴或输入原始文本内容..."
            style={{ ...inputStyle, height: 180, resize: 'vertical', lineHeight: 1.6 }}
          />
        </div>
      )}

      {/* 别名（仅新建模式显示） */}
      {!isAppend && (
        <div style={{ marginBottom: 20 }}>
          <div style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 6 }}>知识库别名（可选）</div>
          <input
            type="text"
            value={alias}
            onChange={e => setAlias(e.target.value)}
            placeholder="例如：知识库 v1"
            style={inputStyle}
          />
        </div>
      )}

      {/* 提交 */}
      <button
        onClick={handleSubmit}
        disabled={submitting}
        style={{
          padding: '10px 28px',
          borderRadius: 7,
          border: 'none',
          background: submitting ? 'var(--bg-raised)' : 'var(--accent)',
          color: submitting ? 'var(--text-muted)' : '#fff',
          fontSize: 14,
          cursor: submitting ? 'not-allowed' : 'pointer',
          fontWeight: 500,
          transition: 'background 0.15s',
        }}
      >
        {submitting ? '提交中...' : isAppend ? '追加文件' : '开始构建'}
      </button>

      {/* 错误 */}
      {error && (
        <div style={{
          marginTop: 16,
          padding: '10px 14px',
          background: 'rgba(220,38,38,0.1)',
          border: '1px solid var(--danger)',
          borderRadius: 6,
          color: 'var(--danger)',
          fontSize: 13,
        }}>
          {error}
        </div>
      )}

      {/* 成功 */}
      {result && (
        <div style={{
          marginTop: 16,
          padding: '12px 16px',
          background: 'rgba(22,163,74,0.1)',
          border: '1px solid var(--success)',
          borderRadius: 6,
          color: 'var(--success)',
          fontSize: 13,
          lineHeight: 1.7,
        }}>
          <div>{isAppend ? '追加任务已提交' : '构建任务已提交'}</div>
          <div style={{ color: 'var(--text-secondary)', marginTop: 4 }}>
            pipeline_id: <span style={{ color: 'var(--accent-text)', fontFamily: 'monospace' }}>{result.pipeline_id}</span>
            {result.batch_id && (
              <>
                <br />
                batch_id: <span style={{ color: 'var(--accent-text)', fontFamily: 'monospace' }}>{result.batch_id}</span>
              </>
            )}
          </div>
          <div style={{ color: 'var(--text-muted)', marginTop: 4, fontSize: 12 }}>
            可在「日志」页面查看{isAppend ? '追加' : '构建'}进度
          </div>
        </div>
      )}
    </div>
  )
}
