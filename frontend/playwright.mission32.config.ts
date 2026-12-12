/** Synthetic circulation pilot: isolated CP150 seed and servers, not CP150 acceptance. */
import { defineConfig } from '@playwright/test'
import base from './playwright.cp150.config'
export default defineConfig({ ...base, testMatch: /mission32-circulation\.pilot\.ts/ })
