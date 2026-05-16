# Stochastic Battlefield

An AI-driven board game where three agents (A, B, and C) compete for territory control. The game implements stochastic search algorithms, specifically Expectiminimax with Alpha-Beta pruning, to simulate strategic decision-making in a battlefield environment with environmental hazards and supply drops.

## Features

- GUI implementation using Dear PyGui.
- AI search engine with configurable depths and pruning.
- Stochastic gameplay with chance events (combat outcomes, minefields, earthquakes).
- Supply drops and territory fortification mechanics.

## How to Run

### Prerequisites

Ensure you have Python installed and the required dependency:

```bash
pip install dearpygui
```

### Starting the Game

Run the main script to launch the GUI:

```bash
python main.py
```

The game configuration (board size, rounds, layout, and agent start positions) is loaded from `board.txt`.

## Results Analysis

The `analyze_results.py` script is used to perform statistical comparisons between different AI configurations.

### Usage

```bash
python analyze_results.py
```

### Functionality

The script parses result files generated during gameplay to analyze:

1. **Win Rates**: Calculates the percentage of wins for each agent across multiple games.
2. **Search Efficiency**: Compares the number of nodes explored vs pruned.
3. **Configuration Impact**: Specifically compares performance metrics for:
   - Different search depths (e.g., Depth 5 vs Depth 7).
   - Deterministic vs Stochastic gameplay.
   - Efficiency gains from Alpha-Beta pruning.

Note: The script expects files named `results_DEPTH_A_5.txt`, `results_DEPTH_A_7.txt`, `results_Deterministic.txt`, and `results_Deterministic_NoPrune.txt` to be present in the directory to generate the full comparative report.
