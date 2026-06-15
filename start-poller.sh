#!/bin/bash
# Start the background polling service locally
# Usage: ./start-poller.sh

set -e

cd "$(dirname "$0")"

echo "🚀 Starting JobHunter Polling Service"
echo ""
echo "📋 Environment:"
echo "   POLL_INTERVAL_MINUTES: ${POLL_INTERVAL_MINUTES:-30} min"
echo "   Database: ${DB_HOST:-127.0.0.1}:${DB_PORT:-5432}"
echo ""
echo "Make sure Cloud SQL Proxy is running:"
echo "   cloud-sql-proxy neon-glyph-444412-d5:us-central1:agentme-sql --port 5432"
echo ""
echo "🔄 Polling will run in background and check all companies every ${POLL_INTERVAL_MINUTES:-30} minutes"
echo "Press Ctrl+C to stop"
echo ""

# Run the poller
python3 backend/service/poller.py
