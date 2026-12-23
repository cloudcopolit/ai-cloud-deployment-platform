#!/bin/sh
# After you brought the Arabic pages of the guide in line with the English ones: writes into each
# which English text it follows. The tests fail until this is done (backend/tests/test_arabic.py).
set -eu
cd "$(dirname "$0")/../../backend/app/knowledge/guide"
for page in ar/*.md; do
  of=$(sha256sum "$(basename "$page")" | cut -c1-12)
  sed -i "1,5s/^of:.*/of: $of/" "$page"
done
