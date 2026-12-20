# Laguna Optimizer

A small Windows program that helps you spend your gold and materials in **Laguna Rosa** as efficiently as possible. You copy a few numbers from the game, and it tells you:

- which building to hire employees in next (best payback first),
- how to split all your current gold across buildings in one go,
- which building to upgrade with your materials,
- where to place your heroes,
- where to use your Commerce Books.

It does not touch the game in any way: it only does the maths for you.

## Download and start

1. Install [Python 3](https://www.python.org/downloads/) (free). During setup, tick **"Add python.exe to PATH"**.
2. **[Download the optimizer (zip)](https://github.com/dzuntini/Laguna-Optimizer/archive/refs/heads/main.zip)** and unzip it anywhere you like.
3. Double-click `Start Laguna Optimizer.bat`.

The program is a single readable Python file, [`laguna_optimiseur.pyw`](laguna_optimiseur.pyw), with nothing else to install: you can check what it does before running it.

## Guide

The full guide (first setup, everyday use, tips, troubleshooting) is in [Instructions.txt](Instructions.txt).

## Update to a new version

The program checks for a new version at startup and offers to install it: answer Yes and it updates itself and restarts. Your `laguna_donnees.json` (all your data) is kept. The previous version is saved as `laguna_optimiseur.pyw.bak`.

To update by hand, download the zip again and replace the old files with the new ones, keeping your `laguna_donnees.json`.
