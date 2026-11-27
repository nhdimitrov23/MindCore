# LiberHack contributor instructions

- Shared origin: https://github.com/nhdimitrov23/liberhack.git
- Shared branch: `main`
- Run all documented Windows CMD commands from the verified repository root. Each teammate chooses their own clone path.
- Keep edits within the approved project scope. Follow the current specification in `docs/APPROVED_SPEC.md` and record decisions in `docs/DECISIONS.md`.
- Use JavaScript and JSX for the Next.js frontend and Python with FastAPI and Pydantic for the backend. Keep the frontend and backend independently runnable and document changes to the API contract.
- Use trustworthy sources for research and data. Record the publisher, original URL, and relevant date in the document that uses the source. Verify that the source supports the claim.
- Only one computer develops at a time. Before handing off, update `docs/STATUS.md` and `docs/SESSION_HANDOFF.md` with the current work, verification results, and next steps. The incoming developer verifies origin, branch, and status before starting. Share the verified commit SHA in the handoff message.
- Review the staged diff for credentials, generated output, and unrelated files before committing. Never commit real credentials or force-push, reset, or discard another developer's work. Stop on unexpected repository changes and coordinate with the team.
