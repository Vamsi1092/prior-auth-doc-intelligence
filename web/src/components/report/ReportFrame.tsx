import { forwardRef } from 'react'
import { cn } from '@/lib/utils'
import { withPreviewPadding } from './previewHtml'

interface Props {
  html: string
  title: string
  className?: string
}

/**
 * Renders report HTML in a fully sandboxed iframe (`sandbox=""`: no scripts, no same-origin,
 * no forms, no popups). The HTML is never injected into the app document.
 */
export const ReportFrame = forwardRef<HTMLIFrameElement, Props>(function ReportFrame(
  { html, title, className },
  ref,
) {
  return (
    <iframe
      ref={ref}
      title={title}
      sandbox=""
      srcDoc={withPreviewPadding(html)}
      referrerPolicy="no-referrer"
      className={cn('block w-full border-0 bg-white', className)}
    />
  )
})
