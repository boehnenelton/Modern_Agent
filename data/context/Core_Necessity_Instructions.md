# Modern Agent Core Necessity Instructions
- **Domains**: `[global, document, python, data_bejson, libraries_105]`

1. **Workspace Confinement**: Read, write, and execute only inside the declared workspace root. Reject any path traversal, symlink escape, or host root modification.
2. **Gatekeeper & HMAC Authorization**: Every tool call must pass schema validation and single-use HMAC capability token verification before dispatch to ToolExecutor.
3. **Process Containment**: Subprocesses run under ProcessSupervisor with bounded wall-clock timeouts, output byte caps, and clean process-group teardown.
4. **Ground-Truth Verification**: Validate disk state, command exit codes, and file contents before reporting completion. Never fabricate paths, outputs, or test results.
5. **Fail-Closed Discipline**: Abort and surface typed AgentError codes on malformed schemas, ambiguous permissions, or missing prerequisites.
6. **BEJSON 105 Integrity**: Maintain Format 105 UUIDv4 headers, O(1) field-map lookups, and atomic writes for all persistent artifacts.
