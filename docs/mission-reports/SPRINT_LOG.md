# Full-capability sprint decisions

## 2026-12-13 — Phase A investigation
- Decision: use the authorized Arena session branch rather than the requested branch name. Reason: the session branch is fixed and already differs from the requested PR base. Alternative: creating or switching branches is not permitted in this session.
- Decision: test the dev-module-fetch hypothesis using two production Vite bundles served through Vite preview with API proxying, one with the fault stack's explicit 3000 ms timeout. Reason: build-time environment differs between fault and normal clients; sharing one bundle would invalidate fault tests. Alternative: keep using the development server, which does not test the hypothesis. One Playwright worker and zero retries remain unchanged. Vite preview uses Node HTTP keep-alive. This is an experiment, not a proven root cause or fix.
- Decision: retain Compose logs, container inventory and state/health prior to cleanup even when earlier steps fail. Alternative: rely on truncated cleanup logs. CI uses synthetic data and ephemeral credentials; artifacts still require repository access control.
- Baseline: Actions run 49072503606 on 0a6768be1a8deca9eba9087d24b75a54bcb09b8e failed the deployment-image OCR gate; native Windows job succeeded. This is not evidence for the modified SHA or for repeated reliability.
- Local checks on the working tree: `npm ci --no-audit --no-fund`, `node scripts/build-e2e.mjs`, `npm run typecheck`, and `npm run e2e:verify-shape` passed on Linux with Node 22.22.3; inventory is 130 tests. These are not browser execution or Windows evidence.
- CI experiment: run 49083874742 tests 7baff6950f397d1847e9b926026ccae726a1557d; results must be read from Actions and cannot be attributed to subsequent commits.
