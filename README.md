# Rengashotelli (Flask + SQLite) – GitHub valmis paketti

## Paikallinen ajo
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
source .venv/bin/activate

pip install -r requirements.txt
python app.py
```
Avaa: http://127.0.0.1:5000

## Render (HTTPS + PWA)
1) Tee GitHub-repo ja uploadaa tämän paketin tiedostot.
2) Render.com → New → Web Service → valitse repo
3) Build: `pip install -r requirements.txt`
4) Start: `gunicorn app:app`

## PWA asennus
- Android Chrome: valikko → Install app
- iPhone Safari: Share → Add to Home Screen

## Tietokanta
`rengashotelli.db` syntyy samaan kansioon. Tämä on varaston data.
Tuotantoon suositus: Persistent Disk tai PostgreSQL.
