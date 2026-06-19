import { useEffect, useRef, useState } from 'react'
import cytoscape from 'cytoscape'
import dagre from 'cytoscape-dagre'
import type { GraphData } from '../types'
import { fetchGraph } from '../api'
import { useTheme } from '../theme'

cytoscape.use(dagre)

const ENTITY_COLORS: Record<string, string> = {
  Disease:          '#e74c3c',
  Symptom:          '#e67e22',
  RiskFactor:       '#9b59b6',
  ProtectiveFactor: '#1abc9c',
  Treatment:        '#2ecc71',
  Outcome:          '#f39c12',
  Concept:          '#3498db',
}

function getColor(entityType?: string): string {
  return entityType ? (ENTITY_COLORS[entityType] ?? '#95a5a6') : '#95a5a6'
}

interface Props {
  pipelineId: string
}

export default function GraphViewer({ pipelineId }: Props) {
  const containerRef = useRef<HTMLDivElement>(null)
  const cyRef        = useRef<cytoscape.Core | null>(null)
  const [loading, setLoading]     = useState(false)
  const [error, setError]         = useState<string | null>(null)
  const [nodeCount, setNodeCount] = useState(0)
  const [edgeCount, setEdgeCount] = useState(0)
  const [tooltip, setTooltip]     = useState<{ label: string; type: string; x: number; y: number } | null>(null)
  const { colors } = useTheme()
  const { graphLabelColor, graphEdgeColor, graphBgColor, graphLabelDim } = colors

  useEffect(() => {
    if (!pipelineId || !containerRef.current) return

    let cancelled = false
    setLoading(true)
    setError(null)
    setNodeCount(0)
    setEdgeCount(0)

    if (cyRef.current) {
      cyRef.current.destroy()
      cyRef.current = null
    }

    fetchGraph(pipelineId)
      .then((data: GraphData) => {
        if (cancelled || !containerRef.current) return

        const elements: cytoscape.ElementDefinition[] = [
          ...data.nodes.map(n => ({
            data: {
              id:         n.id,
              label:      n.label,
              entityType: n.entity_type,
              color:      getColor(n.entity_type),
            },
          })),
          ...data.edges.map(e => ({
            data: {
              id:     e.id,
              source: e.source,
              target: e.target,
              label:  e.label,
            },
          })),
        ]

        const cy = cytoscape({
          container: containerRef.current,
          elements,
          style: [
            {
              selector: 'node',
              style: {
                'width':               45,
                'height':              45,
                'background-color':    'data(color)',
                'label':               'data(label)',
                'color':               graphLabelColor,
                'font-size':           11,
                'text-valign':         'bottom',
                'text-halign':         'center',
                'text-margin-y':       4,
                'text-max-width':      80,
                'text-wrap':           'ellipsis',
                'shadow-blur':         16,
                'shadow-color':        'data(color)',
                'shadow-opacity':      0.7,
                'shadow-offset-x':     0,
                'shadow-offset-y':     0,
                'cursor':              'pointer',
              } as any,
            },
            {
              selector: 'edge',
              style: {
                'width':               1.5,
                'line-color':          graphEdgeColor,
                'target-arrow-color':  graphEdgeColor,
                'target-arrow-shape': 'triangle',
                'curve-style':         'bezier',
                'label':               'data(label)',
                'font-size':           9,
                'color':               graphLabelDim,
                'text-background-opacity': 0.7,
                'text-background-color':   graphBgColor,
                'text-background-padding': '2px',
              } as any,
            },
            {
              selector: 'node:selected',
              style: {
                'border-width': 3,
                'border-color': '#ffffff',
              } as any,
            },
          ] as any,
          layout: {
            name:      'dagre',
            rankDir:   'TB',        // 从上到下分层
            nodeSep:   60,          // 同层节点间距
            rankSep:   80,          // 层间距
            edgeSep:   10,
            padding:   40,
            animate:   false,       // 静态布局，不抖动
          } as any,
          background: graphBgColor as any,
          userZoomingEnabled:    true,
          userPanningEnabled:    true,
          boxSelectionEnabled:   false,
          minZoom: 0.1,
          maxZoom: 4,
        } as any)

        cyRef.current = cy

        // 节点悬浮气泡
        cy.on('mouseover', 'node', (evt) => {
          const node = evt.target
          if (!containerRef.current) return
          const pos = node.renderedPosition()
          setTooltip({
            label: node.data('label'),
            type:  node.data('entityType') || '',
            x:     pos.x,
            y:     pos.y - 36,
          })
        })
        cy.on('mouseout', 'node', () => setTooltip(null))

        if (!cancelled) {
          setNodeCount(data.nodes.length)
          setEdgeCount(data.edges.length)
        }
      })
      .catch(e => { if (!cancelled) setError(e.message) })
      .finally(() => { if (!cancelled) setLoading(false) })

    return () => {
      cancelled = true
      cyRef.current?.destroy()
      cyRef.current = null
    }
  }, [pipelineId, graphLabelColor, graphEdgeColor, graphBgColor, graphLabelDim])

  // 容器尺寸变化时重新适应视图
  useEffect(() => {
    if (!containerRef.current) return
    const ro = new ResizeObserver(() => {
      cyRef.current?.resize()
      cyRef.current?.fit(undefined, 40)
    })
    ro.observe(containerRef.current)
    return () => ro.disconnect()
  }, [])

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
      {/* 图例 */}
      <div style={{
        padding: '8px 12px',
        background: 'var(--bg-surface)',
        borderBottom: '1px solid var(--border)',
        display: 'flex',
        alignItems: 'center',
        gap: 16,
        flexShrink: 0,
        flexWrap: 'wrap',
      }}>
        {Object.entries(ENTITY_COLORS).map(([type, color]) => (
          <span key={type} style={{
            display: 'flex', alignItems: 'center', gap: 4,
            fontSize: 12, color: 'var(--text-secondary)',
          }}>
            <span style={{
              width: 10, height: 10, borderRadius: '50%',
              background: color, display: 'inline-block',
              boxShadow: `0 0 6px ${color}`,
            }} />
            {type}
          </span>
        ))}
        {!loading && nodeCount > 0 && (
          <span style={{ marginLeft: 'auto', fontSize: 12, color: 'var(--text-muted)' }}>
            {nodeCount} 节点 · {edgeCount} 关系
          </span>
        )}
      </div>

      {/* 图容器 */}
      <div style={{ flex: 1, position: 'relative', background: 'var(--bg-graph)' }}>
        {loading && (
          <div style={{
            position: 'absolute', inset: 0,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            color: 'var(--text-secondary)', fontSize: 14, pointerEvents: 'none',
            zIndex: 1,
          }}>
            加载图数据中...
          </div>
        )}
        {error && (
          <div style={{
            position: 'absolute', inset: 0,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            color: 'var(--danger)', fontSize: 14,
          }}>
            {error}
          </div>
        )}
        {!loading && !error && nodeCount === 0 && (
          <div style={{
            position: 'absolute', inset: 0,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            color: 'var(--text-muted)', fontSize: 14,
          }}>
            该流水线暂无图数据（可能尚未完成构建）
          </div>
        )}
        <div ref={containerRef} style={{ width: '100%', height: '100%' }} />
        {tooltip && (
          <div style={{
            position: 'absolute',
            left: tooltip.x,
            top:  tooltip.y,
            transform: 'translate(-50%, -100%)',
            padding: '6px 10px',
            borderRadius: 6,
            background: 'var(--bg-surface)',
            color: 'var(--text-primary)',
            fontSize: 12,
            lineHeight: 1.4,
            boxShadow: '0 2px 8px rgba(0,0,0,0.25)',
            border: '1px solid var(--border)',
            pointerEvents: 'none',
            zIndex: 10,
            whiteSpace: 'nowrap',
            maxWidth: 280,
            overflow: 'hidden',
            textOverflow: 'ellipsis',
          }}>
            <div style={{ fontWeight: 600 }}>{tooltip.label}</div>
            <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 2 }}>
              <span style={{
                display: 'inline-block', width: 8, height: 8, borderRadius: '50%',
                background: getColor(tooltip.type), marginRight: 4, verticalAlign: 'middle',
              }} />
              {tooltip.type}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
