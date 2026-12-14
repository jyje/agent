# Notebooks

Run Jupyter from the repository root with `uv run --group notebooks jupyter lab` and open [01-offline-sdk.ipynb](01-offline-sdk.ipynb). It covers an offline FakeLLM pattern, streaming, a Deep Agents tool call, and a LangGraph approval.

Keep notebooks runnable from a clean kernel. Place reusable Python code in `core/` and enforce behavior in `tests/`. Keep credentials out of notebook cells and saved outputs.
