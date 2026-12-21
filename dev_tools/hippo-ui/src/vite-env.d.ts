/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** HippoDb endpoint, resolved from hippo.config.ts at the project root. */
  readonly VITE_HIPPO_BASE_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
