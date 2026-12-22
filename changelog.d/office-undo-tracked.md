Fixed: `ws start --undo` no longer deletes a file that Git tracks; it takes out only its own part where that is safe, otherwise leaves the file as it is, and names it.
