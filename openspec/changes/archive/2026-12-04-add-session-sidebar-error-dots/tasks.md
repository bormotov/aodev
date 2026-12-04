# Tasks

## 1. Session sidebar alerts

- [x] 1.1 Reuse the shared error dot in the project, session, and pending-plan alerts in `Sessions.tsx`. Keep the accessible alert text, each Retry action, and the capability checks. Extend `Sessions.test.tsx` and the existing sidebar alert coverage in `ChangePlans.test.tsx` to verify one dot per failed read, no dots on a healthy load, and independent removal after a successful retry.
- [x] 1.2 Check the three failure notices in the desktop sidebar and narrow-screen drawer. Verify first-line dot alignment when the pending-plan message wraps and keyboard access to Retry. Run `just web-test` and `just web-lint`.
