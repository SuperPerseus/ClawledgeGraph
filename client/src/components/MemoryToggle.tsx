interface MemoryToggleProps {
  enabled: boolean
  onToggle: (enabled: boolean) => void
}

export default function MemoryToggle({ enabled, onToggle }: MemoryToggleProps) {
  return (
    <button
      onClick={() => onToggle(!enabled)}
      title={enabled ? '关闭记忆功能' : '开启记忆功能'}
      style={{
        display: 'flex',
        alignItems: 'center',
        gap: 6,
        padding: '6px 12px',
        background: enabled ? 'var(--accent)' : 'var(--bg-raised)',
        color: enabled ? 'white' : 'var(--text-secondary)',
        border: 'none',
        borderRadius: 6,
        fontSize: 13,
        cursor: 'pointer',
        transition: 'all 0.2s',
      }}
    >
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
        {enabled ? (
          <path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm-2 15l-5-5 1.41-1.41L10 14.17l7.59-7.59L19 8l-9 9z"/>
        ) : (
          <path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm0 18c-4.41 0-8-3.59-8-8s3.59-8 8-8 8 3.59 8 8-3.59 8-8 8z"/>
        )}
      </svg>
      <span>{enabled ? '记忆开启' : '记忆关闭'}</span>
    </button>
  )
}
