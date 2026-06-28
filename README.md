# ResumeIQ – AI Resume Analyzer

A full-stack web application that analyzes resumes with AI to generate ATS scores, skill gap analysis, career path recommendations, and personalized learning roadmaps.

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend | Python / Flask |
| Database | SQLite (drop-in MySQL swap) |
| Auth | Flask-Login + Flask-Bcrypt |
| PDF Parsing | PyMuPDF (fitz) |
| DOCX Parsing | python-docx |
| Frontend | Bootstrap 5 + Vanilla JS |
| Fonts | Inter + Space Grotesk |

## Features

- **User Auth** — Register, login, logout with bcrypt-hashed passwords
- **Resume Upload** — PDF & DOCX, max 16 MB, stored in `/uploads`
- **Text Extraction** — Full text extraction from PDF and DOCX
- **ATS Score** — 0-100 score across 7 criteria (contact, skills, experience, education, projects, certifications, keywords)
- **Skill Detection** — Parses dedicated Skills section + keyword matching
- **Strengths & Weaknesses** — Rule-based analysis of resume completeness
- **Missing Skills** — Compares against 40+ high-value tech skills
- **Improvement Suggestions** — Actionable writing and formatting tips
- **Career Path Matching** — Matches skills to 8 tech career paths with % scores
- **Learning Roadmap** — 10-step ordered roadmap for the best-matched career
- **Dashboard** — All resumes with ATS scores, progress bars, quick actions
- **History** — All analyses stored in DB for future access

## Quick Start

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Run the app
```bash
python app.py
```

Visit `http://localhost:5000`

### 3. Switch to MySQL (optional)

The app uses SQLite by default. To use MySQL:

1. Install: `pip install flask-mysqldb`
2. Replace `sqlite3` imports with `MySQLdb`
3. Update `get_db()` to use MySQL connection parameters
4. Change `?` placeholders to `%s` in SQL queries

Example MySQL config to add to `app.config`:
```python
app.config['MYSQL_HOST'] = 'localhost'
app.config['MYSQL_USER'] = 'root'
app.config['MYSQL_PASSWORD'] = 'yourpassword'
app.config['MYSQL_DB'] = 'resume_analyzer'
```

## Database Schema

```sql
users       (id, name, email, password, created_at)
resumes     (id, user_id, filename, filepath, original_name, upload_date)
analyses    (id, resume_id, user_id, extracted_name, extracted_email,
             extracted_phone, education, skills, projects, certifications,
             experience, ats_score, strengths, weaknesses, missing_skills,
             suggestions, career_paths, learning_roadmap, raw_text, analyzed_at)
```

## Project Structure

```
resume_analyzer/
├── app.py                  # Flask app, routes, parser, analyzer
├── requirements.txt
├── resume_analyzer.db      # SQLite DB (auto-created)
├── uploads/                # Uploaded resume files
├── templates/
│   ├── base.html           # Navbar, footer, flash messages
│   ├── index.html          # Landing page
│   ├── login.html
│   ├── register.html
│   ├── dashboard.html      # Resume list + stats
│   ├── upload.html         # Drag-and-drop uploader
│   ├── analysis.html       # Full analysis report
│   └── profile.html
└── static/
    ├── css/style.css       # Dark theme design system
    └── js/main.js          # Interactions
```

## Security

- Passwords hashed with bcrypt (12 rounds)
- File uploads validated by extension and MIME type
- Filenames sanitized with `werkzeug.utils.secure_filename`
- User isolation: all DB queries filter by `user_id`
- `MAX_CONTENT_LENGTH` = 16 MB enforced by Flask
- `SECRET_KEY` should be set via environment variable in production

## Production Notes

```bash
# Use a real secret key
export SECRET_KEY=$(python -c "import secrets; print(secrets.token_hex(32))")

# Run with gunicorn
pip install gunicorn
gunicorn -w 4 -b 0.0.0.0:8000 app:app
```
