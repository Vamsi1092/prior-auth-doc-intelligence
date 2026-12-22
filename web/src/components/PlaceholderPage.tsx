import { Construction } from 'lucide-react'
import { Card } from '@/components/ui/card'
import { EmptyState } from './EmptyState'
import { PageHeader } from './PageHeader'

interface PlaceholderPageProps {
  title: string
  description: string
  /** What the screen will contain and which hooks it composes. */
  plan: string
}

/** Temporary page body for routes whose screen is built by another work package. */
export function PlaceholderPage({ title, description, plan }: PlaceholderPageProps) {
  return (
    <>
      <PageHeader title={title} description={description} />
      <Card>
        <EmptyState icon={Construction} title="This screen is being built" description={plan} />
      </Card>
    </>
  )
}
