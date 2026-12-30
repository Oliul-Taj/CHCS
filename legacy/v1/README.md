# Legacy: CHCS v1 (Flask prototype)

This folder holds the original single-file Flask prototype (`app.py`, Jinja2 `templates/`,
`setup.sh`). It is kept for reference only and is **no longer developed**.

The current application is **CHCS v2** in [`../../v2/`](../../v2/). Start there:

```bash
cd v2
docker compose up --build      # or follow v2/README.md for local development
```

To run the legacy prototype anyway (from this folder):

```bash
cd legacy/v1
pip install -r requirements.txt
python app.py                 # http://localhost:5000
```

The legacy app reads the shared district map from the repository `data/` folder.
