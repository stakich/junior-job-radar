#!/bin/sh
# Copies a dump of the server database to this laptop and keeps the last 14 days.
set -eu
dir="$HOME/backups/junior-job-radar"
mkdir -p "$dir"
# Write to a temporary name first, so a failed dump never looks like a good backup.
ssh -o BatchMode=yes junior-job-radar 'docker exec junior-job-radar-db-1 pg_dump -U job_radar -d job_radar -Fc' > "$dir/.partial"
test -s "$dir/.partial"
mv "$dir/.partial" "$dir/$(date +%F).dump"
find "$dir" -name '*.dump' -mtime +14 -delete
