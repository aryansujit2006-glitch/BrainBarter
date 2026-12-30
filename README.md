# BrainBarter
A local Flask + SQLite knowledge marketplace demo. Python 3.10+ required.

## Run on Windows (VS Code terminal)
```
cd BrainBarter
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```
Open http://127.0.0.1:5000 . The database and uploads folder are created automatically. Register two users to test paid listing, screenshot submission, seller approval, content access and review. Free items unlock immediately.

Admin login: `admin` / `admin123` (first run only). Set `ADMIN_PASSWORD` before first launch to override. Change default credentials before any shared deployment; this demo has no password change UI. Set a stable, strong `SECRET_KEY` environment variable for persistent sessions. The app uses a random key per restart otherwise. Passwords are PBKDF2-SHA256 hashes via Werkzeug. The admin display hides the actual hash.

Pricing is a deterministic simulated heuristic, not a trained AI model. Payments are mock only; no payment provider or real money transfer is integrated. Captcha is a simple demo arithmetic check, not bot protection. Screenshots are private to transaction participants and admins. SQLite and uploads must be backed up together. For public production use, add a production WSGI server, HTTPS, secure cookies, rate limiting, stronger abuse controls, malware scanning, a proper admin credential rotation flow, privacy policies and payment provider integration. The built-in server is for local development only. Sample seller login: `studio` / `demo12345` (first run only; override with `DEMO_SELLER_PASSWORD` before initialization). Use this account to approve sample sales, or register two users to test your own listings. Remove demo accounts and rotate credentials before public deployment.
