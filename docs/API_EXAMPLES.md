# Sample API requests and responses

Use the API base URL (local: http://localhost:8000) and
`Authorization: Bearer <REDACTED_TOKEN>` for authenticated requests.
IDs below are illustrative placeholders, represented by example integers in JSON.
See `/docs` for the complete OpenAPI schemas.

## Priority override (ADMIN)

```http
PATCH /tickets/<ticket_id>/priority
Content-Type: application/json

{"priority":"HIGH"}
```

200 OK (selected fields from the ticket response):

```json
{"id":101,"priority":"HIGH","status":"OPEN","sla":{"due_at":"2026-12-24T12:00:00Z","elapsed_hours":1.0,"remaining_hours":3.0,"is_breached":false,"sla_status":"ON_TRACK"}}
```

The original creation timestamp remains the SLA start. Resolved or closed
tickets reject overrides with 409.

## Add a comment (authorized ticket reader)

```http
POST /tickets/<ticket_id>/comments
Content-Type: application/json

{"body":"Investigating the reported issue.","is_internal":true}
```

201 Created (staff-only example):

```json
{"id":201,"ticket_id":101,"author_id":301,"body":"Investigating the reported issue.","is_internal":true,"created_at":"2026-12-24T09:00:00Z"}
```

Employees can submit public comments only. GET /tickets/<ticket_id>/comments
returns the visible comments as an array.

## Ticket change history

```http
GET /tickets/<ticket_id>/history?offset=0&limit=20
```

200 OK:

```json
[{"id":401,"ticket_id":101,"actor_id":301,"field_changed":"priority","old_value":"MEDIUM","new_value":"HIGH","created_at":"2026-12-24T09:00:00Z"}]
```

The response follows the current ticket access scope.

## Activity logs (ADMIN)

```http
GET /activity-logs?action=update_ticket_priority&entity_type=ticket&outcome=SUCCESS&offset=0&limit=20
```

200 OK:

```json
{"items":[{"id":501,"actor_id":301,"action":"update_ticket_priority","entity_type":"ticket","entity_id":101,"outcome":"SUCCESS","details":{},"created_at":"2026-12-24T09:00:00Z"}],"total":1,"offset":0,"limit":20}
```

An empty result has `"items":[]` and `"total":0`. The optional filters
also accept actor_id and entity_id. Access outside the allowed role or
ticket scope returns a sanitized 403 response.
