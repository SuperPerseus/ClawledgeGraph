import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import remarkMath from 'remark-math'
import rehypeKatex from 'rehype-katex'
import rehypeHighlight from 'rehype-highlight'
import 'katex/dist/katex.min.css'
import type { Message } from '../types'

interface Props {
  message: Message
}

export default function MessageBubble({ message }: Props) {
  const isUser = message.role === 'user'

  return (
    <div style={{
      display: 'flex',
      justifyContent: isUser ? 'flex-end' : 'flex-start',
      marginBottom: 16,
    }}>
      <div style={{
        maxWidth: '78%',
        padding: isUser ? '10px 14px' : '14px 18px',
        borderRadius: 12,
        fontSize: '0.9rem',
        lineHeight: 1.7,
        wordBreak: 'break-word',
        background: isUser ? 'var(--accent)' : 'var(--msg-ai-bg)',
        color: isUser ? '#fff' : 'var(--msg-ai-text)',
        borderBottomRightRadius: isUser ? 2 : 12,
        borderBottomLeftRadius: isUser ? 12 : 2,
      }}>
        {isUser ? (
          <span style={{ whiteSpace: 'pre-wrap' }}>{message.content}</span>
        ) : (
          <div className="markdown-body">
            <ReactMarkdown
              remarkPlugins={[remarkGfm, remarkMath]}
              rehypePlugins={[rehypeKatex, rehypeHighlight]}
            >
              {message.content}
            </ReactMarkdown>
          </div>
        )}
      </div>
    </div>
  )
}
