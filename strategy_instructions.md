# MARKO Strategy Development Guide

This guide defines the **Strategy Package Contract** for the MARKO Platform. Follow these instructions to create strategy repositories that can be installed and executed by the MARKO engine.

## 1. Repository Structure

A valid strategy package is a Git repository with the following minimum structure:

```
my-strategy-repo/
├── strategy.py         # [REQUIRED] Entrypoint containing the strategy class
├── metadata.json       # [REQUIRED] Configuration and telemetry schema
├── README.md           # [OPTIONAL] Documentation for users
└── requirements.txt    # [OPTIONAL] Extra dependencies (Note: auto-install not yet supported)
```

## 2. The Strategy Entrypoint (`strategy.py`)

The `strategy.py` file must define a Python class that implements the MARKO `IStrategy` interface.

### Minimal Example
```python
from typing import List, Any

# You don't need to import IStrategy, but you must match its signature.
# The class name must match what you define in metadata.json 'entrypoint'.

class MyMomentumStrategy:
    def __init__(self, params: dict):
        """
        Initialize strategy with parameters.
        params: dictionary of configuration values (e.g. {'period': 14})
        """
        self.params = params
        self.period = params.get('period', 14)

    def step(self, bar, state: Any) -> tuple[List[Any], Any]:
        """
        Called on every market bar.
        
        Args:
            bar: The current candle/bar object (has .close, .open, etc.)
            state: Arbitrary state object passed back from previous step (or None)
            
        Returns:
            (actions, new_state)
            actions: List of Order objects (or empty list)
            new_state: Updated state to pass to next step
        """
        # Logic here...
        return [], state
```

### Key Rules
1.  **Class Name**: The class name (e.g., `MyMomentumStrategy`) acts as the `entrypoint`.
2.  **Constructor**: Must accept a single `params` argument (dict).
3.  **Step Method**: Must implement `step(self, bar, state)`.
4.  **No Global State**: Store all state in `self` or the returned `state` object. The engine may instantiate your class multiple times.
5.  **Imports**: Avoid importing `live_engine` internals unless necessary. Standard libraries (`math`, `statistics`, `pandas` etc.) are safe.

## 3. Metadata Configuration (`metadata.json`)

This file tells the engine how to load and interact with your strategy.

```json
{
  "entrypoint": "MyMomentumStrategy",
  "version": "1.0.0",
  "description": "A robust momentum strategy using RSI and MACD.",
  "author": "Jane Doe",
  "telemetry_schema": {
    "fields": ["rsi", "macd", "signal_strength"],
    "graphs": [
      { "name": "Momentum Indicators", "fields": ["rsi", "macd"] }
    ]
  },
  "default_params": {
    "rsi_period": 14,
    "macd_fast": 12,
    "macd_slow": 26
  }
}
```

### Fields
*   `entrypoint`: **(Critical)** Must exactly match the Python class name in `strategy.py`.
*   `version`: Semantic version string.
*   `telemetry_schema`: Defines what custom data your strategy exposes for the frontend dashboard.
*   `default_params`: Default values for strategy instance configuration.

## 4. Versioning & Git Workflow

The MARKO engine enforces **Immutable Versioning**.

*   **Tags are King**: The engine installs strategies by **Git Tag** (e.g., `v1.0.1`) or **Commit SHA**.
*   **Do Not Use Floating Branches**: Installing from `main` or `master` is discouraged for production as code can change unexpectedly.
*   **Release Workflow**:
    1.  Commit your changes.
    2.  Tag the release: `git tag v1.0.0`
    3.  Push tags: `git push origin v1.0.0`

## 5. Post-Migration Steps (Backend Integration)

Once your strategy is in a Git repository:

1.  **Install the Strategy**:
    Use the Admin API to register it with the engine.
    ```bash
    POST /api/v2/admin/strategies/install
    {
      "repository_url": "https://github.com/username/my-strategy-repo.git",
      "version": "v1.0.0"
    }
    ```

2.  **Create Instances**:
    If you are migrating an existing strategy (e.g., replacing `Strategies.json` entry), you need to update the database to use the new definition.
    *   The `/install` endpoint will create a *new* Strategy Definition (e.g. named `my-strategy-repo_v1.0.0`).
    *   You can then create new instances pointing to this new Definition ID using the DB or API.

3.  **Cleanup**:
    Once verified, you can delete the old local python file from `live_engine/strategies/`.
