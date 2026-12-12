# Mission 25 — post-push verification addendum

This addendum does not amend or replace the contemporaneous [English](MISSION25-REPORT-EN.md) and [Persian](MISSION25-REPORT-FA.md) reports. It records evidence that was unavailable when those reports were written.

Final Mission 25 commit: `18eac3b7af3e0cf4931b3664999225ba3a6c7932`. The [exact-SHA CI run 46587833590](https://github.com/asgareyvazi/DrillAI/actions/runs/46587833590) completed **failure**: its Linux certification job failed at **Deployment-image CP135 OCR quality**. Both native Windows certification and independent Windows frontend reliability jobs succeeded. The preceding Linux backend/PostgreSQL, supply-chain, roadmap, browser and CP150 steps succeeded. This is not a passing release certification; synthetic OCR, software tests and Windows CI are not independent field or customer qualification.

The frozen OCR corpus had 308/384 critical fields (80.21%), English 190/192, Persian 118/192; compact 88/96, single-column 88/96, table 50/96, two-column 82/96; CER 0.108396, WER 0.155069. The unchanged gates require at least 90% overall and per stratum, CER at most 0.15, WER at most 0.20. Corpus SHA256 `31aca80b4323fe470d34705e36038296ef620adb7525373f5196c9f561b6735d`. No independent holdout or field validation was established.

Mission 25's post-push inventory contained 1,253 entries, SHA256 `7b1ba46de03475c25fc58684745fa415e7e45415dc0a946b6e5ee71f01a1c5b9`; its 24 inherited untracked browser files and four protected Mission 21 evidence files were reported unchanged. The then-observed remote main was `bfa066b28e0071880cb9191a4f1d47fdaa143e04`. Mission 26 performed a fresh independent start inventory rather than relying on that earlier check.
