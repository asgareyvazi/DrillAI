/** Isolated synthetic physical-architecture browser pilot, using CP150's safe seed and servers. */
import { defineConfig } from '@playwright/test'
import base from './playwright.cp150.config'
export default defineConfig({ ...base, testMatch: /mission31-physical\.pilot\.ts/ })
