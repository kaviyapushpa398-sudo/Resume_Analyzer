import os
import json
import re
import sqlite3
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, session, send_from_directory
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from flask_bcrypt import Bcrypt
from werkzeug.utils import secure_filename
import fitz  # PyMuPDF
from docx import Document

app = Flask(__name__)
app.config['SECRET_KEY'] = 'resume_analyzer_secret_key_2024'
app.config['UPLOAD_FOLDER'] = os.path.join(os.path.dirname(__file__), 'uploads')
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB
app.config['DATABASE'] = os.path.join(os.path.dirname(__file__), 'resume_analyzer.db')

ALLOWED_EXTENSIONS = {'pdf', 'docx'}

bcrypt = Bcrypt(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message_category = 'info'

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# Jinja2 custom filter
app.jinja_env.globals['enumerate'] = enumerate

# ── Database ──────────────────────────────────────────────────────────────────

def get_db():
    conn = sqlite3.connect(app.config['DATABASE'])
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_db() as conn:
        conn.executescript('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS resumes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                filename TEXT NOT NULL,
                filepath TEXT NOT NULL,
                original_name TEXT NOT NULL,
                upload_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            );
            CREATE TABLE IF NOT EXISTS analyses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                resume_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                extracted_name TEXT,
                extracted_email TEXT,
                extracted_phone TEXT,
                education TEXT,
                skills TEXT,
                projects TEXT,
                certifications TEXT,
                experience TEXT,
                ats_score INTEGER,
                strengths TEXT,
                weaknesses TEXT,
                missing_skills TEXT,
                suggestions TEXT,
                career_paths TEXT,
                learning_roadmap TEXT,
                raw_text TEXT,
                analyzed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (resume_id) REFERENCES resumes(id),
                FOREIGN KEY (user_id) REFERENCES users(id)
            );
        ''')

init_db()

# ── User model ────────────────────────────────────────────────────────────────

class User(UserMixin):
    def __init__(self, id, name, email):
        self.id = id
        self.name = name
        self.email = email

@login_manager.user_loader
def load_user(user_id):
    with get_db() as conn:
        row = conn.execute('SELECT * FROM users WHERE id=?', (user_id,)).fetchone()
    if row:
        return User(row['id'], row['name'], row['email'])
    return None

# ── Helpers ───────────────────────────────────────────────────────────────────

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def extract_text_from_pdf(path):
    text = ''
    with fitz.open(path) as doc:
        for page in doc:
            text += page.get_text()
    return text

def extract_text_from_docx(path):
    doc = Document(path)
    return '\n'.join(p.text for p in doc.paragraphs)

def extract_text(path):
    if path.endswith('.pdf'):
        return extract_text_from_pdf(path)
    elif path.endswith('.docx'):
        return extract_text_from_docx(path)
    return ''

# ── Resume Parser ─────────────────────────────────────────────────────────────

def parse_resume(text):
    result = {
        'name': '', 'email': '', 'phone': '',
        'education': [], 'skills': [], 'projects': [],
        'certifications': [], 'experience': []
    }

    lines = [l.strip() for l in text.splitlines() if l.strip()]

    # Email
    email_match = re.search(r'[\w.+-]+@[\w-]+\.[a-zA-Z]{2,}', text)
    result['email'] = email_match.group() if email_match else ''

    # Phone
    phone_match = re.search(r'(\+?\d[\d\s\-().]{7,}\d)', text)
    result['phone'] = phone_match.group().strip() if phone_match else ''

    # Name – first non-empty line before email/phone
    for line in lines[:6]:
        if not re.search(r'[@\d]', line) and len(line.split()) <= 5 and len(line) > 2:
            result['name'] = line
            break

    # Section keywords
    section_map = {
        'education': ['education', 'academic', 'qualification', 'degree'],
        'skills': ['skill', 'technical', 'technology', 'competenc', 'expertise', 'tools'],
        'projects': ['project', 'portfolio', 'work sample'],
        'certifications': ['certification', 'certificate', 'credential', 'license', 'award'],
        'experience': ['experience', 'employment', 'work history', 'career', 'job', 'position']
    }

    current_section = None
    section_content = {k: [] for k in section_map}

    for line in lines:
        low = line.lower()
        matched = False
        for sec, keywords in section_map.items():
            if any(k in low for k in keywords) and len(line) < 50:
                current_section = sec
                matched = True
                break
        if not matched and current_section and line not in (result['name'], result['email'], result['phone']):
            section_content[current_section].append(line)

    # Skills extraction
    skill_line = ' '.join(section_content['skills'])
    raw_skills = re.split(r'[,|•\n/]+', skill_line)
    result['skills'] = [s.strip() for s in raw_skills if 2 < len(s.strip()) < 40][:30]

    # Education, projects, certs, experience
    result['education'] = section_content['education'][:10]
    result['projects'] = section_content['projects'][:10]
    result['certifications'] = section_content['certifications'][:10]
    result['experience'] = section_content['experience'][:15]

    return result

# ── ATS Analyzer ──────────────────────────────────────────────────────────────

TECH_SKILLS = [
    'python','java','javascript','typescript','c++','c#','react','angular','vue','node',
    'django','flask','spring','aws','azure','gcp','docker','kubernetes','sql','mongodb',
    'postgresql','redis','git','linux','html','css','rest','graphql','machine learning',
    'deep learning','tensorflow','pytorch','pandas','numpy','spark','hadoop','tableau',
    'power bi','excel','agile','scrum','ci/cd','devops','terraform','ansible'
]

SOFT_SKILLS = ['communication','leadership','teamwork','problem solving','critical thinking',
               'time management','adaptability','creativity','collaboration','presentation']

CAREER_PATHS = {
    'Full-Stack Developer': ['javascript','react','node','sql','html','css','git'],
    'Data Scientist': ['python','machine learning','pandas','numpy','sql','tensorflow','statistics'],
    'DevOps Engineer': ['docker','kubernetes','aws','linux','ci/cd','terraform','git'],
    'Backend Developer': ['python','java','sql','rest','docker','git','postgresql'],
    'Frontend Developer': ['javascript','react','html','css','typescript','vue','angular'],
    'ML Engineer': ['python','machine learning','deep learning','tensorflow','pytorch','pandas'],
    'Cloud Architect': ['aws','azure','gcp','docker','kubernetes','terraform','devops'],
    'Data Analyst': ['sql','python','tableau','excel','power bi','pandas','statistics'],
}

ROADMAPS = {
    'Full-Stack Developer': ['HTML/CSS Fundamentals','JavaScript ES6+','React Framework',
        'Node.js & Express','SQL Databases','REST API Design','Git & Version Control',
        'Docker Basics','Cloud Deployment (AWS/GCP)','Testing & CI/CD'],
    'Data Scientist': ['Python Programming','Statistics & Math','Pandas & NumPy',
        'Data Visualization','Machine Learning (Scikit-learn)','Deep Learning Basics',
        'SQL & Databases','Feature Engineering','Model Deployment','MLOps'],
    'DevOps Engineer': ['Linux Fundamentals','Networking Basics','Git & Version Control',
        'Docker & Containers','Kubernetes Orchestration','CI/CD Pipelines',
        'Terraform (IaC)','AWS/Azure/GCP','Monitoring & Logging','Security Best Practices'],
    'Backend Developer': ['Programming Language Mastery','Data Structures & Algorithms',
        'SQL & NoSQL Databases','REST API Design','Authentication & Security',
        'Caching (Redis)','Message Queues','Microservices','Docker','Cloud Deployment'],
    'Frontend Developer': ['HTML5 & CSS3','JavaScript Fundamentals','React/Vue/Angular',
        'TypeScript','State Management','CSS Frameworks','Testing (Jest)','Performance Optimization',
        'Web Accessibility','Build Tools & Bundlers'],
    'ML Engineer': ['Python & Libraries','Mathematics for ML','Classical ML Algorithms',
        'Deep Learning','Computer Vision / NLP','Model Optimization','MLflow & Experiment Tracking',
        'Model Serving','Feature Stores','End-to-End ML Pipelines'],
    'Cloud Architect': ['Cloud Fundamentals','Networking & Security','AWS/Azure/GCP Core Services',
        'Infrastructure as Code','Containerization','Serverless Architecture',
        'Cost Optimization','High Availability Design','Monitoring & Observability','Compliance & Governance'],
    'Data Analyst': ['Excel & Google Sheets','SQL Mastery','Python Basics',
        'Pandas & Data Wrangling','Data Visualization','Tableau/Power BI','Statistical Analysis',
        'Dashboard Design','Business Acumen','Storytelling with Data'],
}

def analyze_resume(parsed, text):
    skills_lower = [s.lower() for s in parsed['skills']]
    text_lower = text.lower()

    # ATS Score components
    score = 0
    detail = {}

    # Contact info (15)
    contact = (10 if parsed['email'] else 0) + (5 if parsed['phone'] else 0)
    score += contact; detail['contact'] = contact

    # Skills count (25)
    skill_score = min(25, len(parsed['skills']) * 2)
    score += skill_score; detail['skills'] = skill_score

    # Education (15)
    edu_score = min(15, len(parsed['education']) * 3)
    score += edu_score; detail['education'] = edu_score

    # Experience (20)
    exp_score = min(20, len(parsed['experience']) * 2)
    score += exp_score; detail['experience'] = exp_score

    # Projects (10)
    proj_score = min(10, len(parsed['projects']) * 2)
    score += proj_score; detail['projects'] = proj_score

    # Certifications (5)
    cert_score = min(5, len(parsed['certifications']))
    score += cert_score; detail['certifications'] = cert_score

    # Keywords in text (10)
    kw_hits = sum(1 for kw in TECH_SKILLS if kw in text_lower)
    kw_score = min(10, kw_hits)
    score += kw_score; detail['keywords'] = kw_score

    ats_score = min(100, score)

    # Strengths
    strengths = []
    if len(parsed['skills']) >= 8: strengths.append('Strong technical skill set')
    if len(parsed['experience']) >= 5: strengths.append('Solid work experience documented')
    if len(parsed['projects']) >= 3: strengths.append('Good project portfolio')
    if len(parsed['certifications']) >= 2: strengths.append('Professional certifications present')
    if parsed['email'] and parsed['phone']: strengths.append('Complete contact information')
    if kw_hits >= 8: strengths.append('High keyword density for ATS systems')
    if not strengths: strengths.append('Resume submitted — analysis complete')

    # Weaknesses
    weaknesses = []
    if not parsed['skills']: weaknesses.append('No dedicated skills section found')
    if len(parsed['experience']) < 3: weaknesses.append('Limited work experience details')
    if len(parsed['projects']) < 2: weaknesses.append('Few or no projects listed')
    if not parsed['certifications']: weaknesses.append('No certifications mentioned')
    if not parsed['email']: weaknesses.append('Email address missing')
    if len(parsed['skills']) < 5: weaknesses.append('Skill set appears limited')

    # Missing skills vs top tech skills
    present = set(skills_lower) | set(text_lower.split())
    missing = [s for s in TECH_SKILLS if s not in text_lower][:10]

    # Suggestions
    suggestions = [
        'Use strong action verbs (e.g., "Developed", "Architected", "Led") to open each bullet.',
        'Quantify achievements wherever possible (e.g., "Reduced load time by 40%").',
        'Tailor your resume keywords to match the specific job description.',
        'Keep the resume to 1–2 pages with clean, ATS-friendly formatting.',
        'Add a concise professional summary at the top.',
    ]
    if not parsed['certifications']:
        suggestions.append('Consider earning relevant certifications to strengthen your profile.')
    if len(parsed['projects']) < 3:
        suggestions.append('Add 2–3 portfolio projects with links to GitHub or live demos.')

    # Career path matching
    career_scores = {}
    for path, required in CAREER_PATHS.items():
        matched = sum(1 for skill in required if skill in text_lower)
        career_scores[path] = round((matched / len(required)) * 100)

    sorted_careers = sorted(career_scores.items(), key=lambda x: x[1], reverse=True)
    top_careers = [{'path': c, 'match': s} for c, s in sorted_careers[:4]]

    # Learning roadmap based on top career
    top_career = sorted_careers[0][0] if sorted_careers else 'Full-Stack Developer'
    roadmap = ROADMAPS.get(top_career, ROADMAPS['Full-Stack Developer'])

    return {
        'ats_score': ats_score,
        'score_breakdown': detail,
        'strengths': strengths,
        'weaknesses': weaknesses,
        'missing_skills': missing,
        'suggestions': suggestions,
        'career_paths': top_careers,
        'learning_roadmap': {'career': top_career, 'steps': roadmap},
    }

# ── Routes ────────────────────────────────────────────────────────────────────

@app.route('/')
def index():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    return render_template('index.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        confirm = request.form.get('confirm_password', '')

        if not all([name, email, password]):
            flash('All fields are required.', 'danger')
            return render_template('register.html')
        if password != confirm:
            flash('Passwords do not match.', 'danger')
            return render_template('register.html')
        if len(password) < 6:
            flash('Password must be at least 6 characters.', 'danger')
            return render_template('register.html')

        hashed = bcrypt.generate_password_hash(password).decode('utf-8')
        try:
            with get_db() as conn:
                conn.execute('INSERT INTO users (name, email, password) VALUES (?,?,?)',
                             (name, email, hashed))
            flash('Account created! Please log in.', 'success')
            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            flash('Email already registered.', 'danger')
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        with get_db() as conn:
            row = conn.execute('SELECT * FROM users WHERE email=?', (email,)).fetchone()
        if row and bcrypt.check_password_hash(row['password'], password):
            user = User(row['id'], row['name'], row['email'])
            login_user(user)
            next_page = request.args.get('next')
            return redirect(next_page or url_for('dashboard'))
        flash('Invalid email or password.', 'danger')
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('index'))

@app.route('/dashboard')
@login_required
def dashboard():
    with get_db() as conn:
        resumes = conn.execute(
            '''SELECT r.*, a.ats_score, a.id as analysis_id
               FROM resumes r
               LEFT JOIN analyses a ON r.id = a.resume_id
               WHERE r.user_id=?
               ORDER BY r.upload_date DESC''',
            (current_user.id,)
        ).fetchall()
    return render_template('dashboard.html', resumes=resumes)

@app.route('/upload', methods=['GET', 'POST'])
@login_required
def upload():
    if request.method == 'POST':
        if 'resume' not in request.files:
            flash('No file selected.', 'danger')
            return redirect(request.url)
        file = request.files['resume']
        if file.filename == '':
            flash('No file selected.', 'danger')
            return redirect(request.url)
        if not allowed_file(file.filename):
            flash('Only PDF and DOCX files are allowed.', 'danger')
            return redirect(request.url)

        original_name = secure_filename(file.filename)
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"{current_user.id}_{timestamp}_{original_name}"
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)

        with get_db() as conn:
            cursor = conn.execute(
                'INSERT INTO resumes (user_id, filename, filepath, original_name) VALUES (?,?,?,?)',
                (current_user.id, filename, filepath, original_name)
            )
            resume_id = cursor.lastrowid

        # Extract and analyze
        text = extract_text(filepath)
        parsed = parse_resume(text)
        analysis = analyze_resume(parsed, text)

        with get_db() as conn:
            conn.execute('''
                INSERT INTO analyses (resume_id, user_id, extracted_name, extracted_email,
                    extracted_phone, education, skills, projects, certifications, experience,
                    ats_score, strengths, weaknesses, missing_skills, suggestions,
                    career_paths, learning_roadmap, raw_text)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ''', (
                resume_id, current_user.id,
                parsed['name'], parsed['email'], parsed['phone'],
                json.dumps(parsed['education']),
                json.dumps(parsed['skills']),
                json.dumps(parsed['projects']),
                json.dumps(parsed['certifications']),
                json.dumps(parsed['experience']),
                analysis['ats_score'],
                json.dumps(analysis['strengths']),
                json.dumps(analysis['weaknesses']),
                json.dumps(analysis['missing_skills']),
                json.dumps(analysis['suggestions']),
                json.dumps(analysis['career_paths']),
                json.dumps(analysis['learning_roadmap']),
                text[:5000]
            ))

        flash('Resume uploaded and analyzed successfully!', 'success')
        return redirect(url_for('view_analysis', resume_id=resume_id))
    return render_template('upload.html')

@app.route('/analysis/<int:resume_id>')
@login_required
def view_analysis(resume_id):
    with get_db() as conn:
        resume = conn.execute(
            'SELECT * FROM resumes WHERE id=? AND user_id=?',
            (resume_id, current_user.id)
        ).fetchone()
        if not resume:
            flash('Resume not found.', 'danger')
            return redirect(url_for('dashboard'))
        analysis = conn.execute(
            'SELECT * FROM analyses WHERE resume_id=? AND user_id=?',
            (resume_id, current_user.id)
        ).fetchone()

    if not analysis:
        flash('No analysis found for this resume.', 'warning')
        return redirect(url_for('dashboard'))

    def jl(val):
        try: return json.loads(val) if val else []
        except: return []

    def jd(val):
        try: return json.loads(val) if val else {}
        except: return {}

    data = {
        'resume': resume,
        'analysis': analysis,
        'skills': jl(analysis['skills']),
        'education': jl(analysis['education']),
        'experience': jl(analysis['experience']),
        'projects': jl(analysis['projects']),
        'certifications': jl(analysis['certifications']),
        'strengths': jl(analysis['strengths']),
        'weaknesses': jl(analysis['weaknesses']),
        'missing_skills': jl(analysis['missing_skills']),
        'suggestions': jl(analysis['suggestions']),
        'career_paths': jl(analysis['career_paths']),
        'learning_roadmap': jd(analysis['learning_roadmap']),
    }
    return render_template('analysis.html', **data)

@app.route('/download/<int:resume_id>')
@login_required
def download_resume(resume_id):
    with get_db() as conn:
        resume = conn.execute(
            'SELECT * FROM resumes WHERE id=? AND user_id=?',
            (resume_id, current_user.id)
        ).fetchone()
    if not resume:
        flash('File not found.', 'danger')
        return redirect(url_for('dashboard'))
    return send_from_directory(app.config['UPLOAD_FOLDER'],
                               resume['filename'],
                               as_attachment=True,
                               download_name=resume['original_name'])

@app.route('/delete_resume/<int:resume_id>', methods=['POST'])
@login_required
def delete_resume(resume_id):
    with get_db() as conn:
        resume = conn.execute(
            'SELECT * FROM resumes WHERE id=? AND user_id=?',
            (resume_id, current_user.id)
        ).fetchone()
        if resume:
            try:
                os.remove(resume['filepath'])
            except FileNotFoundError:
                pass
            conn.execute('DELETE FROM analyses WHERE resume_id=?', (resume_id,))
            conn.execute('DELETE FROM resumes WHERE id=?', (resume_id,))
    flash('Resume deleted.', 'info')
    return redirect(url_for('dashboard'))

@app.route('/profile')
@login_required
def profile():
    with get_db() as conn:
        stats = conn.execute(
            '''SELECT COUNT(r.id) as total_resumes,
                      AVG(a.ats_score) as avg_score,
                      MAX(a.ats_score) as best_score
               FROM resumes r
               LEFT JOIN analyses a ON r.id = a.resume_id
               WHERE r.user_id=?''',
            (current_user.id,)
        ).fetchone()
    return render_template('profile.html', stats=stats)

if __name__ == '__main__':
    app.run(debug=True, port=5000)
