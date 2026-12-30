# Contributing to DataX

Bug reports, ideas and pull requests are welcome.

## Reporting a problem

Say what you did, what you expected and what happened. A small file that reproduces the problem helps most. Please don't attach real personal or confidential data.

If you find a security problem, report it privately to the maintainers instead of opening a public issue.

## Making a change

1. Set the project up as described in the [README](README.md#quick-start).
2. For anything large, open an issue first so the approach can be agreed.
3. Make the change, and add or update a test when backend behaviour changes.
4. Run the checks:

   ```powershell
   cd backend
   .venv\Scripts\python -m pytest -n 4
   ```

   ```powershell
   cd frontend
   npm run build
   ```

5. Open a pull request that explains what changed and why.

## Principles

- Never change a user's data without their approval, and keep every change reversible.
- Say what a result means and what it doesn't. An outlier is not an error, and a risk score is not a probability.
- Label synthetic data as synthetic, and don't publish figures that nobody measured.
- If you change an analysis method, rerun `python -m scripts.evaluate` and update `docs/EVALUATION.md`.
