import { isRouteErrorResponse, Link, useRouteError } from 'react-router'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { ErrorState } from './ErrorState'

/** Router `errorElement`: render crashes and loader errors, with a way home. */
export function RouteError() {
  const error = useRouteError()
  const message = isRouteErrorResponse(error)
    ? new Error(`${error.status} ${error.statusText}`)
    : error
  return (
    <div className="mx-auto max-w-xl p-6">
      <Card>
        <ErrorState error={message} title="This page crashed" />
        <div className="flex justify-center pb-6">
          <Button asChild variant="outline">
            <Link to="/">Back to dashboard</Link>
          </Button>
        </div>
      </Card>
    </div>
  )
}
