#!/bin/bash

# Exit on error
set -euo pipefail

echo "Validating and packaging InfiniBot extension for Chrome Web Store..."
python3 publish/build.py --out-dir dist
