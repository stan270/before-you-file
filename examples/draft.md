# Exporting a cobalt palette drops the final swatch

The CSV exporter is in `src/palette.py`.

## Steps to reproduce
1. Create a palette containing three cobalt swatches.
2. Export it as CSV and count the data rows.

## Expected behavior
The CSV contains three data rows in the original order.

## Actual behavior
Only two rows appear. The last swatch is absent.

## Environment
Palette editor 2.4, Python 3.12 on Linux
