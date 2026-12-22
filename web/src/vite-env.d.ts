/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Override the API base path (default `/api`, proxied by Vite). */
  readonly VITE_API_BASE?: string
}
