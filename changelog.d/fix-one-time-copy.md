Fixed: `ws start` run with `uvx` or `pipx run` wrote hooks that pointed into their cache and were dead once it was cleared; it now stops before it writes and names the install command.
