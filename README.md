# Marko V4 Pure Strategy

This repository contains the "Marko V4 Pure" strategy logic, packaged for the MARKO Platform.

## Structure
- `strategy.py`: Contains the `MarkoV4Pure` class and `MarkoV4State` definition.
- `metadata.json`: Defines the strategy entrypoint, configuration parameters, and telemetry schema.
- `requirements.txt`: Python dependencies.

## Strategy Details
Marko V4 uses a regime-switching logic based on a Hidden Markov Model (HMM) to detect market regimes (Stable vs. Unstable) and modulated by Volatility filters.

## Installation
This package is designed to be installed by the MARKO Engine via the Strategy Management API.
