Fixed: `ws start` now keeps every leading UTF-8 BOM of a JSON client file it merges into, not just the first, so a file with a doubled BOM keeps its exact bytes.
