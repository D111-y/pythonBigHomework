# Repository Guidelines

## Project Structure

GameScope compares Steam reviews, prices, and player counts across six game categories.

- `spider/` collects Steam data. `data/wave1/` holds first-round samples, and `data/clean/` contains cleaned tables and reports.
- `analysis/clean.py` applies sample filters. `analysis/eda.py` calculates exploratory statistics.
- `dashboard/serve.py` runs the Flask dashboard and FastAPI WebSocket service together. Keep data access in `dashboard/services/`, chart definitions in `dashboard/charts/`, and page markup in `dashboard/templates/`.
- `tests/` covers cleaning, dashboard behavior, and snapshot replay. `sql/` contains optional MySQL scripts.

## Local Development

Run these PowerShell commands from the GameScope repository root. Python 3.13 is recommended. Skip the first command if the virtual environment already exists.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -X utf8 -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -X utf8 dashboard/serve.py
```

Open [GameScope](http://127.0.0.1:8765). Append `--port 9000` if the default port is busy. The dashboard uses local CSV files and bundled ECharts assets. No frontend build, database setup, or fresh crawl is required.

## Coding Style and Naming

Use four spaces for Python indentation, `snake_case` for modules and functions, and `PascalCase` for classes. Keep Chinese labels and reports in UTF-8. Follow nearby formatting conventions. The repository has no configured formatter or linter.

## Testing

Run the full standard-library `unittest` suite before submitting changes.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
```

Name files `test_*.py` and methods `test_*`. No coverage threshold is configured. Add regression cases for changed behavior. For example, price filters should count only zero-priced games as free and exclude unknown prices. For sampling changes, also run `.\.venv\Scripts\python.exe -X utf8 spider/sample_wave2.py --verify`.

## Commits and Pull Requests

Recent commits use short Chinese summaries, sometimes with a scope such as `feat(dashboard): 完善逐图分析与项目总结`. Keep each commit focused. In pull requests, describe the change, link relevant issues, and list checks run. Include screenshots for visible dashboard changes and explain any changes to sample counts or filtering rules.
