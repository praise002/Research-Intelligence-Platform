#!/bin/sh -e
# Apply database migrations. Run before deploying; Vercel does not run them.
alembic upgrade head
