# Testing

MindPy uses `pytest` for unit and integration tests. The development extras in
`pyproject.toml` include the test runner, asyncio support, coverage, ruff, and
mypy.

## Install Test Dependencies

```bash
pip install -e ".[dev]"
```

Install optional groups when you want to exercise optional surfaces:

```bash
pip install -e ".[dev,api,llm]"
```

API tests are skipped automatically if FastAPI's test client is unavailable.
LLM provider tests avoid network calls and use local fake providers unless a
test explicitly targets an external provider boundary.

## Run Tests

```bash
pytest
```

Run unit-marked tests:

```bash
pytest -m unit
```

Run integration-marked tests:

```bash
pytest -m integration
```

Run a focused module:

```bash
pytest tests/test_protocol.py -v
```

## Coverage

```bash
pytest --cov=mindpy --cov-report=term-missing
```

Generate an HTML coverage report:

```bash
pytest --cov=mindpy --cov-report=html
```

Open `htmlcov/index.html` in a browser to inspect missed lines.

## Static Checks

```bash
ruff check .
mypy mindpy
```

The suite is designed to be deterministic and offline by default. Tests that
need filesystem state should use `tmp_path`; external services, network calls,
and long-running bot connections should be replaced with boundary fakes or
standard-library mocks.
