"""Local/hosted launcher: python -m study from the atlas-rp repository root."""
import os
from pathlib import Path
import secrets
import shutil


def main():
    from dotenv import load_dotenv
    # Local secrets stay ignored; explicit host environment variables always win.
    project = Path(__file__).resolve().parent.parent
    load_dotenv(project / ".env.local", override=False)
    load_dotenv(project / ".env", override=False)
    # Keep a local research key across restarts without putting it in source code or logs.
    root = Path(__file__).resolve().parent
    data = Path(os.getenv("STUDY_DATABASE", str(root / "data" / "study.sqlite3"))).parent
    postgres = bool(os.getenv("DATABASE_URL"))
    if postgres and len(os.getenv("STUDY_ADMIN_TOKEN", "")) < 24:
        raise RuntimeError("PostgreSQL hosting requires a persistent STUDY_ADMIN_TOKEN environment secret")
    if not postgres:
        data.mkdir(parents=True, exist_ok=True)
    # Containers keep editable settings on their persistent volume, with source read-only.
    if not postgres and os.getenv("STUDY_INITIALIZE_CONFIG") == "1":
        destination = Path(os.environ["STUDY_CONFIG"])
        if not destination.exists():
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / "config.toml", destination)
    if not os.getenv("STUDY_ADMIN_TOKEN"):
        key_file = data / "admin-key.txt"
        if not key_file.exists():
            fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(secrets.token_urlsafe(32) + "\n")
        os.environ["STUDY_ADMIN_TOKEN"] = key_file.read_text().strip()
        print(f"Researcher key is stored privately at {key_file}; use it at /researcher.")
    import uvicorn
    uvicorn.run("study.server:app", host="0.0.0.0", port=int(os.getenv("PORT", "3000")), access_log=False)


if __name__ == "__main__":
    main()
