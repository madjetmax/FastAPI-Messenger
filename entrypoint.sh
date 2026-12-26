#!/bin/sh
set -e

echo "Running migrations..."

alembic upgrade head

echo "Starting application..."

mkdir uploads
mkdir uploads/chats
mkdir uploads/chats/private
mkdir uploads/chats/groups

exec "$@"
