import { useEffect, useState } from 'react'
import {
  Briefcase,
  ChevronRight,
  FilePlus2,
  LayoutDashboard,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  ScrollText,
  ShieldCheck,
  Activity,
  type LucideIcon,
} from 'lucide-react'
import { Link, NavLink, Outlet, useLocation, useMatches, type UIMatch } from 'react-router'
import { Button } from '@/components/ui/button'
import { Separator } from '@/components/ui/separator'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { useBreadcrumbLabels } from '@/lib/breadcrumbs'
import { cn } from '@/lib/utils'
import { EnvironmentBadge } from './EnvironmentBadge'
import { HealthDot } from './HealthDot'
import { ThemeToggle } from './ThemeToggle'

interface NavItem {
  to: string
  label: string
  icon: LucideIcon
  end?: boolean
}
const NAV: NavItem[] = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/cases', label: 'Cases', icon: Briefcase },
  { to: '/cases/new', label: 'New case', icon: FilePlus2, end: true },
  { to: '/policies', label: 'Policies', icon: ScrollText },
  { to: '/runs', label: 'Runs', icon: Activity },
]

/** Route `handle` shape. `crumb` is the static breadcrumb label for the route. */
export interface RouteHandle {
  crumb?: string
}

function Brand({ collapsed }: { collapsed: boolean }) {
  return (
    <Link to="/" className="flex items-center gap-2.5 rounded-md px-1 py-1" aria-label="Dox home">
      <span className="bg-sidebar-primary text-sidebar flex size-8 shrink-0 items-center justify-center rounded-lg">
        <ShieldCheck className="size-4.5" aria-hidden="true" />
      </span>
      {!collapsed && (
        <span className="leading-tight">
          <span className="block text-sm font-semibold text-white">Dox</span>
          <span className="text-sidebar-muted block text-[11px]">Prior auth review</span>
        </span>
      )}
    </Link>
  )
}

function SidebarNav({ collapsed, onNavigate }: { collapsed: boolean; onNavigate?: () => void }) {
  const { pathname } = useLocation()
  return (
    <nav aria-label="Primary" className="flex flex-col gap-0.5 px-2">
      {NAV.map(({ to, label, icon: Icon, end }) => {
        // "Cases" stays active on /cases/:id but not on /cases/new (which has its own item).
        const forceInactive = to === '/cases' && pathname === '/cases/new'
        const link = (
          <NavLink
            key={to}
            to={to}
            end={end}
            onClick={onNavigate}
            className={({ isActive }) =>
              cn(
                'text-sidebar-foreground flex h-9 items-center gap-3 rounded-md px-2.5 text-[13px] font-medium transition-colors',
                'hover:bg-sidebar-accent hover:text-white',
                isActive && !forceInactive && 'bg-sidebar-accent text-white',
                collapsed && 'justify-center px-0',
              )
            }
          >
            {({ isActive }) => (
              <>
                <Icon
                  className={cn(
                    'size-4 shrink-0',
                    isActive && !forceInactive && 'text-sidebar-primary',
                  )}
                  aria-hidden="true"
                />
                {collapsed ? <span className="sr-only">{label}</span> : label}
              </>
            )}
          </NavLink>
        )
        return collapsed ? (
          <Tooltip key={to}>
            <TooltipTrigger asChild>{link}</TooltipTrigger>
            <TooltipContent side="right">{label}</TooltipContent>
          </Tooltip>
        ) : (
          link
        )
      })}
    </nav>
  )
}

function Breadcrumbs() {
  const matches = useMatches() as UIMatch<unknown, RouteHandle | undefined>[]
  const labels = useBreadcrumbLabels()
  const crumbs = matches
    .filter((m) => m.handle?.crumb || labels[m.pathname])
    .map((m) => ({ to: m.pathname, label: labels[m.pathname] ?? m.handle!.crumb! }))
  // Index routes share their parent's pathname: keep one crumb per path.
  const unique = crumbs.filter((c, i) => c.to !== crumbs[i - 1]?.to)
  if (unique.length === 0) return null
  return (
    <nav aria-label="Breadcrumb" className="min-w-0">
      <ol className="flex items-center gap-1 text-[13px]">
        {unique.map((c, i) => {
          const last = i === unique.length - 1
          return (
            <li key={c.to} className="flex min-w-0 items-center gap-1">
              {i > 0 && (
                <ChevronRight
                  className="text-muted-foreground size-3.5 shrink-0"
                  aria-hidden="true"
                />
              )}
              {last ? (
                <span aria-current="page" className="truncate font-medium">
                  {c.label}
                </span>
              ) : (
                <Link
                  to={c.to}
                  className="text-muted-foreground hover:text-foreground truncate rounded"
                >
                  {c.label}
                </Link>
              )}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}

/**
 * App chrome: skip link, collapsible dark sidebar, top bar (breadcrumb, environment badge,
 * health, theme), main landmark with <Outlet />, and the persistent synthetic-data notice.
 */
export function AppShell() {
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return localStorage.getItem('dox-sidebar') === 'collapsed'
    } catch {
      return false
    }
  })
  const [mobileOpen, setMobileOpen] = useState(false)
  const { pathname } = useLocation()

  useEffect(() => {
    try {
      localStorage.setItem('dox-sidebar', collapsed ? 'collapsed' : 'open')
    } catch {
      /* ignore */
    }
  }, [collapsed])
  useEffect(() => setMobileOpen(false), [pathname])

  return (
    <div className="bg-background flex min-h-screen">
      <a
        href="#main"
        className="bg-primary text-primary-foreground sr-only z-[100] rounded-md px-3 py-2 text-sm focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        Skip to content
      </a>

      {/* Desktop sidebar */}
      <aside
        className={cn(
          'bg-sidebar border-sidebar-border sticky top-0 hidden h-screen shrink-0 flex-col border-r transition-[width] duration-200 md:flex',
          collapsed ? 'w-[60px]' : 'w-60',
        )}
      >
        <div className={cn('flex h-14 items-center px-3', collapsed && 'justify-center px-0')}>
          <Brand collapsed={collapsed} />
        </div>
        <Separator className="bg-sidebar-border" />
        <div className="flex-1 overflow-y-auto py-3">
          <SidebarNav collapsed={collapsed} />
        </div>
        <div className="border-sidebar-border border-t p-2">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setCollapsed((c) => !c)}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            className="text-sidebar-muted w-full justify-start hover:bg-sidebar-accent hover:text-white data-[c=true]:justify-center"
            data-c={collapsed}
          >
            {collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}
            {!collapsed && 'Collapse'}
          </Button>
        </div>
      </aside>

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 md:hidden">
          <button
            type="button"
            aria-label="Close menu"
            className="absolute inset-0 bg-black/50"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="bg-sidebar relative flex h-full w-64 flex-col">
            <div className="flex h-14 items-center px-3">
              <Brand collapsed={false} />
            </div>
            <Separator className="bg-sidebar-border" />
            <div className="py-3">
              <SidebarNav collapsed={false} onNavigate={() => setMobileOpen(false)} />
            </div>
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="bg-background/85 sticky top-0 z-30 flex h-14 items-center gap-3 border-b px-4 backdrop-blur md:px-6">
          <Button
            variant="ghost"
            size="icon-sm"
            className="md:hidden"
            onClick={() => setMobileOpen(true)}
            aria-label="Open menu"
          >
            <Menu />
          </Button>
          <Breadcrumbs />
          <div className="ml-auto flex items-center gap-3">
            <div className="hidden sm:block">
              <EnvironmentBadge />
            </div>
            <Separator orientation="vertical" className="hidden h-5 sm:block" />
            <HealthDot />
            <ThemeToggle />
          </div>
        </header>

        <main
          id="main"
          tabIndex={-1}
          className="mx-auto w-full max-w-[1400px] flex-1 px-4 py-6 outline-none md:px-6"
        >
          <Outlet />
        </main>

        <footer
          role="contentinfo"
          className="bg-muted text-muted-foreground md:sticky bottom-0 z-20 flex flex-wrap items-center justify-center gap-x-2 border-t px-4 py-1.5 text-center text-xs"
        >
          <ShieldCheck className="size-3.5" aria-hidden="true" />
          <span>
            <strong className="text-foreground/80 font-medium">Synthetic data only.</strong> No real
            patient information. Documentation checks only, not a coverage or clinical decision.
          </span>
        </footer>
      </div>
    </div>
  )
}
