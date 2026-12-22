import { setupServer } from 'msw/node'
import { handlers } from './handlers'

/** Shared MSW server (started in setup.ts). Override per test with `server.use(...)`. */
export const server = setupServer(...handlers)
