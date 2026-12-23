# backend/Dockerfile

# Use an official Python runtime as a parent image
FROM python:3.12-slim

# Safety measures (env vars)
#   - PYTHONDONTWRITEBYTECODE: Prevents Python from writing .pyc files (no need in containers)
#   - PYTHONUNBUFFERED: Ensure logs appear instantly in terminal
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# System Dependencies (Important for Postgres)
RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc libpq-dev \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists*

# Install uv (one static binary, copied from its official image; pinned so a
# new uv release can't change the build)
COPY --from=ghcr.io/astral-sh/uv:0.12.7 /uv /uvx /bin/

# Set the working directory in the container
WORKDIR /app

# Copy only the files needed for dependency installation
COPY pyproject.toml uv.lock ./

# Install project dependencies
#   - UV_PROJECT_ENVIRONMENT=/usr/local: install into the image's own Python
#     instead of a .venv, so uvicorn, alembic and pytest are on PATH for
#     docker-compose's `command:` (and ./backend's bind mount can't hide them)
#   - --frozen: install exactly what uv.lock says; fail rather than re-resolve
#   - --no-install-project: the backend isn't a package, only its dependencies
#   - --inexact: leave what the image already has (pip) instead of removing
#     everything uv.lock doesn't list
#   - --no-cache: nothing kept after the install, so the image stays small
#   - the dev group (pytest/httpx) is included by default, so tests run inside
#     the container
ENV UV_PROJECT_ENVIRONMENT=/usr/local
RUN uv sync --frozen --no-install-project --inexact --no-cache

# Copy the rest of the application code into the container
COPY . .

# Command to run the application
# For now, keep reload to avoid having to restart the container while building features
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]