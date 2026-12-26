# Aether development

When asked to use the Aether team, the main session coordinates. Inspect current files and git status first. Keep planning requests read-only. Treat roadmap ideas as proposals until requested.

1. Define the behavior, one example and a failure case. Agree on JSON fields, nullability and errors. Assign one writer per file including tests. The parent integrates shared files.
2. Use aether_backend for FastAPI and persistence, aether_research for scoring and replay, and aether_frontend for React. Run independent tasks in parallel. Resolve contract changes before continuing.
3. Wait for writers. Ask aether_review to inspect the combined diff. Route confirmed defects back to their owners and recheck fixes.
4. For backend edits run python -m pytest -q and ruff check backend at the root. For frontend edits run npm test and npm run build from frontend and npm run test:e2e for changed flows when configured. Use isolated data and mocked providers. Keep live evaluations off.
5. Report changed files, verification and gaps. Explain one ticker from input to output in simple language and give the next file to read.

Preserve deterministic scoring. Keep AI explanations grounded in verified evidence. Require explicit approval for default weight changes. Separate demo and real accounts. Never expose secrets or place trades. Leave commits, pushes and deployments to explicit requests.

## First prompt

Use the Aether team in read-only mode. Have aether_frontend, aether_backend and aether_research trace one mocked ticker through /screen in parallel. Have aether_review check the proposed plan for saving a research run atomically. Wait for all four and explain the smallest safe change with file paths and tests.
