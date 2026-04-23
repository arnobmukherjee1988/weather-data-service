# Contributing

Thank you for your interest in contributing to the Weather Data Service! This guide will help you get started.

## Development Setup

### 1. Clone the repository
```bash
git clone https://github.com/arnobmukherjee1988/weather-data-service.git
cd weather-data-service
```

### 2. Create a virtual environment
```bash
python3.12 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

### 3. Install in development mode
```bash
pip install -e ".[dev]"
```

## Project Structure

```
weather-data-service/
├── src/                    # Core source code
│   ├── schema.py          # Canonical data schema (DO NOT MODIFY without discussion)
│   ├── ingestion.py       # Main orchestration pipeline
│   ├── router.py          # Data source routing logic
│   ├── date_resolver.py   # Date range handling
│   ├── file_io.py         # File read/write operations
│   ├── harmoniser.py      # Data normalisation
│   └── adapters/          # Data source adapters
│       ├── open_meteo.py
│       ├── met_norway.py
│       └── mesan.py
├── config/                # Configuration templates
├── examples/              # Usage examples
├── api.py                 # FastAPI REST wrapper
├── main.py                # CLI entry point
└── weather_service.py     # Public Python API
```

## Code Style

- **Python version**: 3.10+
- **Formatter**: Black (line length 100)
- **Linter**: Ruff
- **Type hints**: Encouraged for all public functions

Quick format check:
```bash
black --check src/
ruff check src/
```

Format your code:
```bash
black src/
ruff check --fix src/
```

## Schema

The `src/schema.py` file defines the canonical weather data schema. This is the single source of truth for all data being processed.

**Before modifying the schema:**
1. Discuss in an issue first
2. Understand the impact on existing data files
3. Update `SCHEMA_VERSION` if columns change
4. Update all adapters that produce data

## Adding a New Data Source

To add a new weather data source:

1. Create a new adapter file in `src/adapters/my_source.py`
2. Implement a `fetch()` function that returns data in canonical schema format
3. Add router logic in `src/router.py` to decide when to use your source
4. Update `src/ingestion.py` to call your adapter
5. Document the new source in README.md

Adapters should:
- Use the canonical schema from `src/schema.py`
- Return pandas DataFrames with all canonical columns
- Handle errors gracefully (missing data, API failures)
- Log their activity

## Testing

Currently minimal testing. Before adding your changes:

```bash
python main.py --log-level DEBUG  # Manual test with small date range
python api.py  # Test REST API
```

Automated tests are welcome—submit as part of your PR.

## Submitting Changes

1. **Fork** the repository
2. **Create a branch** for your feature: `git checkout -b feature/my-feature`
3. **Make changes** and test them
4. **Commit** with clear messages: `git commit -m "Add support for XYZ source"`
5. **Push** to your fork: `git push origin feature/my-feature`
6. **Submit a Pull Request** with a description of changes

## Pull Request Guidelines

- Reference any related issues (#123)
- Describe what the change does and why
- Include before/after examples if relevant
- Test with multiple date ranges if possible
- Update documentation if needed

## Reporting Issues

Found a bug? Have a suggestion?

**Create an issue** with:
- Clear title describing the problem
- Steps to reproduce (if applicable)
- Expected vs. actual behaviour
- Your environment (Python version, OS, etc.)
- Relevant logs or error messages

## Code of Conduct

Be respectful and constructive. All contributors are expected to follow our code of conduct.

## Questions?

Open a discussion or issue on GitHub.
