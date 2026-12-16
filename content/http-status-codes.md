# HTTP Status Codes

Every HTTP response carries a three-digit status code. The first digit gives the category: 1xx informational, 2xx success, 3xx redirection, 4xx client error and 5xx server error.

| Code | Name | Meaning |
|---|---|---|
| 200 | OK | The request succeeded |
| 201 | Created | A new resource was made |
| 204 | No Content | Success with nothing to return |
| 301 | Moved Permanently | Use the new address from now on |
| 304 | Not Modified | The cached copy is still valid |
| 400 | Bad Request | The request is malformed |
| 401 | Unauthorized | Login is missing or invalid |
| 403 | Forbidden | Logged in, but not allowed |
| 404 | Not Found | No such resource |
| 409 | Conflict | Clashes with the current state |
| 429 | Too Many Requests | Rate limit reached |
| 500 | Internal Server Error | Unexpected failure |
| 503 | Service Unavailable | Overloaded or down for maintenance |

## Retrying

Codes 429 and 503 are often temporary, and a Retry-After header may say how long to wait. Most other 4xx errors will fail again until the request itself changes.
