'use client'

import { useCallback, useEffect, useState } from 'react'
import { Tabs, TabsList, TabsTrigger, TabsContent } from '@/components/ui/tabs'
import { OverviewTab } from '@/components/mcp/OverviewTab'
import { KeysTab } from '@/components/mcp/KeysTab'
import { TasksTab } from '@/components/mcp/TasksTab'
import { ConnectionTab } from '@/components/mcp/ConnectionTab'
import { StudioTab } from '@/components/mcp/StudioTab'
import { Zap, Github, LogOut } from 'lucide-react'

interface ApiKey {
  id: string
  label: string
  masked: string
  sortOrder: number
  status: 'active' | 'exhausted' | 'invalid' | 'paused'
  lastError: string | null
  lastErrorAt: string | null
  lastUsedAt: string | null
  successCount: number
  failCount: number
  createdAt: string
}

export default function Home() {
  const [tab, setTab] = useState('overview')
  const [keys, setKeys] = useState<ApiKey[]>([])
  const [keysLoading, setKeysLoading] = useState(true)
  const [authenticated, setAuthenticated] = useState<boolean | null>(null)
  const [accessToken, setAccessToken] = useState('')
  const [authError, setAuthError] = useState('')
  const [authBusy, setAuthBusy] = useState(false)

  const loadKeys = useCallback(async () => {
    if (!authenticated) return
    try {
      const res = await fetch('/api/keys')
      const data = await res.json()
      setKeys(data.keys || [])
    } catch {
      // silent
    } finally {
      setKeysLoading(false)
    }
  }, [authenticated])

  useEffect(() => {
    fetch('/api/session', { cache: 'no-store' })
      .then((res) => setAuthenticated(res.ok))
      .catch(() => setAuthenticated(false))
  }, [])

  useEffect(() => {
    if (authenticated) loadKeys()
  }, [authenticated, loadKeys])

  const handleLogin = async () => {
    setAuthBusy(true)
    setAuthError('')
    try {
      const res = await fetch('/api/session', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token: accessToken }),
      })
      if (!res.ok) {
        setAuthError('رمز الوصول غير صحيح أو لم يُضبط في Vercel.')
        return
      }
      setAccessToken('')
      setAuthenticated(true)
    } catch {
      setAuthError('تعذر الاتصال بالخادم. حاول مرة أخرى.')
    } finally {
      setAuthBusy(false)
    }
  }

  const handleLogout = async () => {
    await fetch('/api/session', { method: 'DELETE' }).catch(() => {})
    setAuthenticated(false)
    setKeys([])
    setTab('overview')
  }

  const activeCount = keys.filter((k) => k.status === 'active').length
  const totalCount = keys.length

  if (authenticated === null) {
    return <main dir="rtl" className="min-h-screen grid place-items-center bg-background text-muted-foreground">جارٍ التحقق من صلاحية الوصول…</main>
  }

  if (!authenticated) {
    return (
      <main dir="rtl" className="min-h-screen grid place-items-center bg-background px-4">
        <form
          className="w-full max-w-sm rounded-xl border border-border bg-card p-6 shadow-sm space-y-4"
          onSubmit={(event) => { event.preventDefault(); void handleLogin() }}
        >
          <div className="flex items-center gap-3">
            <div className="rounded-lg bg-primary/15 p-2 text-primary"><Zap size={20} /></div>
            <div>
              <h1 className="text-lg font-bold">VYROX — تسجيل الدخول</h1>
              <p className="text-xs text-muted-foreground">لوحة التحكم محمية برمز وصول خاص.</p>
            </div>
          </div>
          <label htmlFor="studio-access-token" className="block text-sm font-medium">رمز الوصول</label>
          <input
            id="studio-access-token"
            type="password"
            autoComplete="current-password"
            value={accessToken}
            onChange={(event) => setAccessToken(event.target.value)}
            className="w-full rounded-md border border-border bg-background px-3 py-2 text-sm"
            placeholder="أدخل STUDIO_WORKER_TOKEN"
            required
          />
          {authError && <p role="alert" className="text-sm text-destructive">{authError}</p>}
          <button type="submit" disabled={authBusy || accessToken.length === 0} className="w-full rounded-md bg-primary px-4 py-2 text-sm font-semibold text-primary-foreground disabled:opacity-50">
            {authBusy ? 'جارٍ التحقق…' : 'دخول'}
          </button>
          <p className="text-xs text-muted-foreground">يُحفظ الرمز في Cookie محمية HttpOnly لمدة 8 ساعات، ولا يُخزّن في JavaScript أو المستودع.</p>
        </form>
      </main>
    )
  }

  return (
    <div className="min-h-screen flex flex-col bg-background">
      {/* Top bar */}
      <header className="border-b border-border bg-card/80 backdrop-blur-sm sticky top-0 z-10">
        <div className="max-w-5xl mx-auto px-4 py-3 flex items-center gap-3">
          <div className="rounded-lg bg-primary/15 p-2 text-primary">
            <Zap size={20} />
          </div>
          <div className="flex-1 min-w-0">
            <h1 className="text-base font-bold leading-tight">خادم MCP لتوليد الوسائط</h1>
            <p className="text-xs text-muted-foreground">
              توليد الصور · توليد الفيديو بصوت · دمج المقاطع
            </p>
          </div>
          <div className="hidden sm:flex items-center gap-2 text-xs">
            <span className="flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 pulse-soft" />
              نقطة /mcp تعمل
            </span>
            <span className="text-muted-foreground">
              المفاتيح: <span className="text-foreground font-medium nums">{activeCount}</span>/{totalCount}
            </span>
            <button type="button" onClick={handleLogout} className="inline-flex items-center gap-1 rounded-md border border-border px-2 py-1 hover:bg-muted" aria-label="تسجيل الخروج">
              <LogOut size={13} /> خروج
            </button>
          </div>
        </div>
      </header>

      {/* Main */}
      <main className="flex-1 max-w-5xl mx-auto w-full px-4 py-5">
        <Tabs value={tab} onValueChange={setTab} className="w-full">
          <TabsList
            className="grid grid-cols-5 w-full mb-5"
            // Tailwind grid-cols-4 = 4 equal columns
          >
            <TabsTrigger value="overview">نظرة عامة</TabsTrigger>
            <TabsTrigger value="keys">
              المفاتيح
              {totalCount > 0 && (
                <span className="ml-1 text-xs text-muted-foreground nums">({totalCount})</span>
              )}
            </TabsTrigger>
            <TabsTrigger value="tasks">المهام الحية</TabsTrigger>
            <TabsTrigger value="connection">الربط</TabsTrigger>
            <TabsTrigger value="studio">الاستوديو</TabsTrigger>
          </TabsList>

          <TabsContent value="overview" className="mt-0">
            <OverviewTab onJump={setTab} />
          </TabsContent>

          <TabsContent value="keys" className="mt-0">
            {keysLoading ? (
              <div className="text-center text-muted-foreground p-8">جارٍ التحميل…</div>
            ) : (
              <KeysTab keys={keys} onChange={loadKeys} />
            )}
          </TabsContent>

          <TabsContent value="tasks" className="mt-0">
            <TasksTab />
          </TabsContent>

          <TabsContent value="connection" className="mt-0">
            <ConnectionTab />
          </TabsContent>

          <TabsContent value="studio" className="mt-0">
            <StudioTab />
          </TabsContent>
        </Tabs>
      </main>

      {/* Footer */}
      <footer className="border-t border-border bg-card/40 mt-auto">
        <div className="max-w-5xl mx-auto px-4 py-3 flex items-center justify-between text-xs text-muted-foreground">
          <span>خادم MCP واحد · Next.js · Turso · MCP Streamable HTTP</span>
          <a
            href="https://github.com/1xnolosser-crypto/merger"
            target="_blank"
            rel="noopener noreferrer"
            className="flex items-center gap-1 hover:text-foreground"
          >
            <Github size={12} /> المستودع
          </a>
        </div>
      </footer>
    </div>
  )
}
