# Button Mashed

A complete, dependency-free Python website for console game reviews. It includes account creation, secure password hashing, login sessions, SQLite persistence, one-review-per-player editing, five-star ratings, search/filter controls, responsive layouts, and motion that respects reduced-motion preferences.

## Run it

```bash
python3 generate_art.py
python3 app.py
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000).

No package install is required. The app uses Python's standard library and creates its SQLite database in `data/button_mashed.db` on first launch.

For a public deployment, set a strong random `BUTTON_MASHED_SECRET`, point `BUTTON_MASHED_DB` at persistent storage, and run behind HTTPS.
