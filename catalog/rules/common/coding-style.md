# Coding Style

## Immutability

Prefer building a new value over changing one in place, because hidden changes to shared data are hard to debug. Mutation is fine where it is local, or where the language or library expects it.

## File Organization

- High cohesion, low coupling
- 200-400 lines typical, 800 max
- Functions under 50 lines, nesting no deeper than 4 levels
- Organize by feature/domain, not by type

## Error Handling

- Handle an error where something useful can be done about it. Otherwise let it propagate.
- Never silently swallow errors
- Provide user-friendly error messages in UI-facing code
- Log detailed error context on the server side

## Input Validation

Validate external data (API responses, user input, file content) at system boundaries, with a schema where available, and fail fast with a clear message.
