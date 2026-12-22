import { http, HttpResponse } from 'msw'
import { caseItems, health, policy } from './fixtures'

/** Default API mocks, matching the real contract. URLs are absolute because jsdom has an origin. */
export const handlers = [
  http.get('*/api/health', () => HttpResponse.json(health)),
  http.get('*/api/policy-versions', () => HttpResponse.json([policy])),
  http.get('*/api/cases', () =>
    HttpResponse.json({ items: caseItems, total: caseItems.length, limit: 100, offset: 0 }),
  ),
]
