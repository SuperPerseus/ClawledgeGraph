import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'

export type Theme = 'dark' | 'light'

/** 主题颜色配置 - 集中管理各组件需要的颜色值 */
export interface ThemeColors {
  // GraphViewer 专用颜色
  graphLabelColor: string
  graphEdgeColor: string
  graphBgColor: string
  graphLabelDim: string
  // 状态标签颜色
  status: {
    success: { text: string; bg: string }
    warning: { text: string; bg: string }
    danger:  { text: string; bg: string }
  }
}

interface ThemeCtx {
  theme: Theme
  toggle: () => void
  colors: ThemeColors
}

const Ctx = createContext<ThemeCtx>({
  theme: 'dark',
  toggle: () => {},
  colors: {
    graphLabelColor: '#e0e0e0',
    graphEdgeColor:  '#4a6cf7',
    graphBgColor:    '#13131f',
    graphLabelDim:   '#888888',
    status: {
      success: { text: '#4ade80', bg: '#0a2d1e' },
      warning: { text: '#fbbf24', bg: '#2d1e0a' },
      danger:  { text: '#f87171', bg: '#2d0a0a' },
    },
  },
})

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setTheme] = useState<Theme>(
    () => (localStorage.getItem('app-theme') as Theme) ?? 'dark',
  )

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme)
    localStorage.setItem('app-theme', theme)
  }, [theme])

  const toggle = () => setTheme(t => (t === 'dark' ? 'light' : 'dark'))

  // 集中计算各组件需要的颜色值
  const colors: ThemeColors = useMemo(() => {
    const isDark = theme === 'dark'
    return {
      graphLabelColor: isDark ? '#e0e0e0' : '#1a1a2e',
      graphEdgeColor:  isDark ? '#4a6cf7'  : '#7a9cf7',
      graphBgColor:    isDark ? '#13131f'  : '#f0f4ff',
      graphLabelDim:   isDark ? '#888888' : '#5a6080',
      status: {
        success: isDark
          ? { text: '#4ade80', bg: '#0a2d1e' }
          : { text: '#16a34a', bg: '#dcfce7' },
        warning: isDark
          ? { text: '#fbbf24', bg: '#2d1e0a' }
          : { text: '#d97706', bg: '#fef3c7' },
        danger: isDark
          ? { text: '#f87171', bg: '#2d0a0a' }
          : { text: '#dc2626', bg: '#fee2e2' },
      },
    }
  }, [theme])

  return <Ctx.Provider value={{ theme, toggle, colors }}>{children}</Ctx.Provider>
}

export const useTheme = () => useContext(Ctx)
