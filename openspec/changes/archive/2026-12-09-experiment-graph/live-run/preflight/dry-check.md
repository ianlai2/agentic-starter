## Dry check before the control's attempt 2 (no agent calls)

CLI used: @anthropic-ai/claude-code@2.1.340 from npm, installed in a scratch prefix and put first on PATH for the driver only; model pinned: --agents claude-cli:sonnet. experiment_graph from the trusted checkout at 62501df; agentgraph from the scratch venv (see agentgraph-identity.txt).

### With the container's installed CLI
claude on PATH: 2.1.341 (Claude Code)
check_graph refuses: agent 'coordinator' runs claude-cli, and its version 2.1.341 is not one the probe covered (2.1.303, 2.1.340); enable it explicitly with --allow-unprobed (Limits.allow_unprobed=True)
  coordinator: permission=read-only unprobed=True vendor=anthropic
  proposer: permission=read-only unprobed=True vendor=anthropic
  implementer: permission=edit unprobed=True vendor=anthropic
  job: permission=edit unprobed=False vendor=local
  verifier: permission=read-only unprobed=True vendor=anthropic
  finisher: permission=read-only unprobed=True vendor=anthropic

### With the probed CLI first on PATH
claude on PATH: 2.1.340 (Claude Code)
check_graph: passes
  coordinator: permission=read-only unprobed=False vendor=anthropic
  proposer: permission=read-only unprobed=False vendor=anthropic
  implementer: permission=edit unprobed=False vendor=anthropic
  job: permission=edit unprobed=False vendor=local
  verifier: permission=read-only unprobed=False vendor=anthropic
  finisher: permission=read-only unprobed=False vendor=anthropic
live_child imports under job_env (python -P -m experiment_graph.live_child --help): rc 0
live child env (job_env) names: ['HOME', 'HTTPS_PROXY', 'LC_CTYPE', 'NODE_EXTRA_CA_CERTS', 'NO_PROXY', 'PATH', 'PYTHONIOENCODING', 'PYTHONPATH', 'REQUESTS_CA_BUNDLE', 'SHELL', 'SSL_CERT_FILE', 'TEMP', 'TERM', 'TMP', 'TMPDIR', 'XDG_DATA_DIRS', 'https_proxy', 'no_proxy']
agent env (child_env) names: ['HOME', 'HTTPS_PROXY', 'LC_CTYPE', 'NODE_EXTRA_CA_CERTS', 'NO_PROXY', 'PATH', 'REQUESTS_CA_BUNDLE', 'SHELL', 'SSL_CERT_FILE', 'TEMP', 'TERM', 'TMP', 'TMPDIR', 'XDG_DATA_DIRS', 'https_proxy', 'no_proxy']
ANTHROPIC_API_KEY in agent env: False | in live child env: False | in this process: False
claude argv (read-only): claude -p --output-format json --strict-mcp-config --settings <scratch>/claude-settings.json --restricted --tools Read,Grep,Glob --permission-mode dontAsk --model sonnet | --bare: False
claude argv (edit): claude -p --output-format json --strict-mcp-config --settings <scratch>/claude-settings.json --restricted --tools Read,Grep,Glob,Edit,Write,MultiEdit --permission-mode dontAsk --model sonnet | --bare: False
