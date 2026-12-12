/** Bounded synthetic topology-to-Program pilot; not full A–E or field qualification. */
import { defineConfig } from '@playwright/test'
import base from './playwright.cp150.config'
export default defineConfig({ ...base, testMatch: /mission35-topology-program\.pilot\.ts/ })
