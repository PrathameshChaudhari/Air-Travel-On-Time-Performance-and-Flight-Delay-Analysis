# Using slim Python image
FROM python:3.11-slim

WORKDIR /app

# Install system dependencies for PostgreSQL, building wheels, and common libraries
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    gcc \
    git \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first for caching
COPY requirements.txt .

# Upgrade pip and install Python dependencies
RUN pip install --upgrade pip setuptools wheel \
    && pip install --no-cache-dir -r requirements.txt

# Copy the rest of the project
COPY . .

# Dagster home
RUN mkdir -p /dagster

ENV PYTHONUNBUFFERED=1

CMD ["bash"]