# Security policy

Reversa is experimental software and has not received an independent security
audit. Do not use it as the only control around high-value or irreversible
actions.

The MCP proxy launches its upstream command with the same operating-system
privileges as Reversa. Policy does not sandbox that process. Control tools also
need an approval boundary before use with an autonomous client.

Please do not open a public issue for a vulnerability that could expose data,
bypass an execution boundary, or corrupt a recovery ledger. Instead, use
GitHub's private vulnerability reporting for this repository.

Include the affected version, a minimal reproduction, expected impact, and any
known mitigation. Reports will be acknowledged when they are received and
coordinated before public disclosure.
