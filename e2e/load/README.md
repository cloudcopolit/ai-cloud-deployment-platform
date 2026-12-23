# Load test

Measures the pages people open most, on tables with the history of 500 teams. Results are kept in [project_context/25](../../project_context/25-scaling-platform-and-apps.md).

```bash
createdb cloudpilot_load                      # the name must end in _load
cd backend                                    # with DATABASE_URL pointing at it, and the usual settings
alembic upgrade head
PYTHONPATH=.:../ai/src python ../e2e/load/data.py > /tmp/tokens.txt
RATE_LIMIT_ENABLED=false uvicorn app.main:app --port 8000 --no-access-log
k6 run -e TOKENS=/tmp/tokens.txt -e RATE=25 ../e2e/load/api.js
```

`RATE` is visits per second, five requests each. The run fails when the 95th percentile of any page passes 300 ms. Set `ACCESS_TOKEN_EXPIRE_MINUTES` before creating the tokens when testing for longer than half an hour.
