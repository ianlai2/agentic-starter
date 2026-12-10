# The driver's preflight, run in the cloud container (task 10.4)

Only the preflight ran (`live_run.preflight`: the clone, then `live_child --doctor` in the
run's environment). No run started and no model was called (`claude --version` only).
The toy project was made as the tests make it (`toy_helpers.adopt_toy`). Paths are
redacted to `<scratch>`.

```
== container claude 2.1.341, toy project: refused
  problem: check_graph refuses: agent 'coordinator' runs claude-cli, and its version 2.1.341 is not one the probe covered (2.1.303, 2.1.340); enable it explicitly with --allow-unprobed (Limits.allow_unprobed=True)
  check_graph: agent 'coordinator' runs claude-cli, and its version 2.1.341 is not one the probe covered (2.1.303, 2.1.340); enable it explicitly with --allow-unprobed (Limits.allow_unprobed=True)
  proposer_bound: 12
  cli implementer: version 2.1.341
  agent env names: HOME HTTPS_PROXY LC_CTYPE NODE_EXTRA_CA_CERTS NO_PROXY PATH REQUESTS_CA_BUNDLE SHELL SSL_CERT_FILE TEMP TERM TMP TMPDIR XDG_DATA_DIRS https_proxy no_proxy
  child env names: HOME HTTPS_PROXY LC_CTYPE NODE_EXTRA_CA_CERTS NO_PROXY PATH PYTHONIOENCODING PYTHONPATH REQUESTS_CA_BUNDLE SHELL SSL_CERT_FILE TEMP TERM TMP TMPDIR XDG_DATA_DIRS https_proxy no_proxy
  ANTHROPIC_API_KEY in either: False
  proposer argv: /opt/node22/bin/claude -p --output-format json --strict-mcp-config --settings <scratch>/claude-settings.json --restricted --tools Read,Grep,Glob --permission-mode dontAsk --model sonnet
  --bare in any argv: False

== probed claude 2.1.340, toy project: passes
  check_graph: passes
  proposer_bound: 12
  cli implementer: version 2.1.340
  cli coordinator: version 2.1.340
  cli proposer: version 2.1.340
  cli verifier: version 2.1.340
  cli finisher: version 2.1.340
  agent env names: HOME HTTPS_PROXY LC_CTYPE NODE_EXTRA_CA_CERTS NO_PROXY PATH REQUESTS_CA_BUNDLE SHELL SSL_CERT_FILE TEMP TERM TMP TMPDIR XDG_DATA_DIRS https_proxy no_proxy
  child env names: HOME HTTPS_PROXY LC_CTYPE NODE_EXTRA_CA_CERTS NO_PROXY PATH PYTHONIOENCODING PYTHONPATH REQUESTS_CA_BUNDLE SHELL SSL_CERT_FILE TEMP TERM TMP TMPDIR XDG_DATA_DIRS https_proxy no_proxy
  ANTHROPIC_API_KEY in either: False
  proposer argv: <scratch>/claude340/node_modules/.bin/claude -p --output-format json --strict-mcp-config --settings <scratch>/claude-settings.json --restricted --tools Read,Grep,Glob --permission-mode dontAsk --model sonnet
  --bare in any argv: False

== probed claude 2.1.340, the starter's root (as the live run had it): refused
  problem: configs/model.toml is not in the clone: --repo must be the case's project root
  check_graph: passes
  proposer_bound: 12
```
