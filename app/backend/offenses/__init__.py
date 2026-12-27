# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Offense ingest — QRadar counterpart of EAC's alerts package.

store.py     normalize /api/siem/offenses documents → unified alert shape; SQLite
ingest.py    poll tail on start_time + status refresh; handle_new_offense
summarize.py one-sentence AI summary at ingest (masked before the model)
broker.py    bounded drop-oldest pub/sub for the SSE stream
"""
