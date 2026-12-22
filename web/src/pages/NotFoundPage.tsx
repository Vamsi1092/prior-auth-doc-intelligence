import { Compass } from 'lucide-react'
import { Link } from 'react-router'
import { EmptyState, PageHeader } from '@/components'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'

export function NotFoundPage() {
  return (
    <>
      <PageHeader title="Page not found" />
      <Card className="mx-auto max-w-xl">
        <EmptyState
          icon={Compass}
          title="Nothing lives at this address"
          description="It may have moved, or the link is wrong."
          action={
            <Button asChild>
              <Link to="/">Back to dashboard</Link>
            </Button>
          }
        />
      </Card>
    </>
  )
}
