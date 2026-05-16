#!/usr/bin/env bash
set -e

# Determine project root (where this script lives)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$SCRIPT_DIR"

# Activate virtual environment
VENV_PATH="$PROJECT_ROOT/venv"
if [ ! -d "$VENV_PATH" ]; then
    echo "Virtual environment not found at $VENV_PATH"
    echo "Please create it first: python3 -m venv venv && source venv/bin/activate && pip install -r backend/requirements.txt"
    exit 1
fi

source "$VENV_PATH/bin/activate"

# Set PYTHONPATH so Celery and Uvicorn can find the backend app
export PYTHONPATH="$PROJECT_ROOT/backend:$PYTHONPATH"

# Ensure log directory exists
LOG_DIR="$PROJECT_ROOT/data/logs"
mkdir -p "$LOG_DIR"
COMBINED_LOG="$LOG_DIR/talentfilter_console.log"

echo "Starting TalentFilter..."

# Check Redis
if ! command -v redis-cli &> /dev/null || ! redis-cli ping > /dev/null 2>&1; then
    echo "Redis is not running. Please start Redis first:"
    echo "  redis-server"
    exit 1
fi

# Start Celery worker in background, output tee'd to log file
echo "Starting Celery worker..." | tee -a "$COMBINED_LOG"
cd "$PROJECT_ROOT/backend"
celery -A app.celery_app worker --loglevel=info --concurrency=3 2>&1 | tee -a "$COMBINED_LOG" &
CELERY_PID=$!

# Start FastAPI, output tee'd to log file
echo "Starting FastAPI server..." | tee -a "$COMBINED_LOG"
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload 2>&1 | tee -a "$COMBINED_LOG" &
UVICORN_PID=$!

cleanup() {
    echo "Shutting down..." | tee -a "$COMBINED_LOG"
    kill $UVICORN_PID 2>/dev/null || true
    kill $CELERY_PID 2>/dev/null || true
    exit 0
}

trap cleanup INT TERM

echo "TalentFilter is running!" | tee -a "$COMBINED_LOG"
echo "API: http://localhost:8000" | tee -a "$COMBINED_LOG"
echo "Logs: $LOG_DIR/"
echo "  talentfilter.log        — structured JSON logs from Python logging"
echo "  talentfilter_console.log— raw console output (tee)"
echo "Press Ctrl+C to stop."
wait