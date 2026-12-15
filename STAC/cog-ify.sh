#!/usr/bin/env bash
# Convert Pilot 1 GeoTIFFs in data/ to COGs, written beside each source as *_cog.tif.
# Requires the LEON-P1-STAC conda environment (rio on PATH).

set -euo pipefail

# rio cogeo validate always exits 0. The summary line is the result.
is_cog() {
  local message
  message=$(rio cogeo validate "$1")
  printf '%s\n' "$message"
  [[ "$message" == *" is a valid cloud optimized GeoTIFF" ]]
}

# exceed_count plus two binary masks; nearest keeps class values in overviews
src="data/P1_AnnualHotspotPersistence 2025_v1.tif"
dst="data/P1_AnnualHotspotPersistence 2025_v1_cog.tif"
if [[ -f "$dst" ]] && is_cog "$dst"; then
  echo "skip $dst"
else
  echo "create $dst"
  rio cogeo create "$src" "$dst" \
    --cog-profile deflate \
    --overview-resampling nearest \
    --use-cog-driver
  if ! is_cog "$dst"; then
    echo "validation failed: $dst" >&2
    exit 1
  fi
fi

# continuous NDTI
src="data/P1_BaselineMonthlyClimatology_2018_2022_v1.tif"
dst="data/P1_BaselineMonthlyClimatology_2018_2022_v1_cog.tif"
if [[ -f "$dst" ]] && is_cog "$dst"; then
  echo "skip $dst"
else
  echo "create $dst"
  rio cogeo create "$src" "$dst" \
    --cog-profile deflate \
    --overview-resampling average \
    --use-cog-driver
  if ! is_cog "$dst"; then
    echo "validation failed: $dst" >&2
    exit 1
  fi
fi
