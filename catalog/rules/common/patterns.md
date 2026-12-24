# Common Patterns

## API Response Format

Use a consistent envelope for the API responses of a new project:
- Include a success/status indicator
- Include the data payload (nullable on error)
- Include an error message field (nullable on success)
- Include metadata for paginated responses (total, page, limit)
