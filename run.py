"""Start the development server: python run.py  (then open http://127.0.0.1:5000).
For a shared deployment use waitress (works on Windows): waitress-serve --port=8000 --call run:app"""
import os

from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "5000")), debug=os.environ.get("FLASK_DEBUG") == "1")
