#!/bin/sh
set -e

echo "Running migrations..."

alembic upgrade head

echo "Starting application..."

mkdir -p uploads
mkdir -p uploads/chats
mkdir -p uploads/chats/private
mkdir -p uploads/chats/groups

exec "$@"
