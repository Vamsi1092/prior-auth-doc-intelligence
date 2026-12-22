import { Toaster as Sonner } from 'sonner'
import { useTheme } from '@/lib/theme'

/** Mounted once in the app root. Fire toasts with `import { toast } from 'sonner'`. */
export function Toaster() {
  const { resolved } = useTheme()
  return (
    <Sonner
      theme={resolved}
      position="bottom-right"
      closeButton
      toastOptions={{
        classNames: {
          toast: '!bg-popover !text-popover-foreground !border-border !shadow-lg',
          description: '!text-muted-foreground',
        },
      }}
    />
  )
}
