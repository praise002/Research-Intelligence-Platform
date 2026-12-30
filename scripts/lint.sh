#!/usr/bin/env bash
set -e
set -x

ruff check src tests scripts
ruff format src tests scripts --check