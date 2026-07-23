from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import psycopg2
from psycopg2.extras import RealDictCursor
import os

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], 
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Read the cloud database URL directly from environment variables safely
DATABASE_URL = os.environ.get("DATABASE_URL")

def get_db_connection():
    try:
        # Pass the connection string string directly to psycopg2
        conn = psycopg2.connect(DATABASE_URL)
        return conn
    except Exception as e:
        print(f"Database connection error: {e}")
        return None

# ==========================================
# DATA MODELS
# ==========================================
class TeamCreate(BaseModel):
    username: str
    password: str
    team_name: str
    school: str
    mission_theme: str

class TeamLogin(BaseModel):
    username: str
    password: str

class JudgeLogin(BaseModel):
    username: str
    password: str

class JudgeCreate(BaseModel):
    username: str
    password: str
    name: str
    role: str

class GradeSubmit(BaseModel):
    team_username: str
    judge_username: str  # Tracks who exactly gave this score
    s_relevance: int
    s_feasibility: int
    s_innovation: int
    s_logic: int
    s_cad: int
    s_presentation: int

class PublishSubmit(BaseModel):
    team_username: str
    s_relevance: int
    s_feasibility: int
    s_innovation: int
    s_logic: int
    s_cad: int
    s_presentation: int
    status: str

class UnlockSubmit(BaseModel):
    team_username: str

class MissionSubmit(BaseModel):
    team_username: str
    dashboard_url: str


# ==========================================
# STUDENT ENDPOINTS
# ==========================================
@app.post("/register")
def register_team(team: TeamCreate):
    conn = get_db_connection()
    if not conn:
        raise HTTPException(status_code=500, detail="Database connection failed")
    
    cursor = conn.cursor()
    try:
        sql = """
            INSERT INTO teams (username, password, team_name, school, mission_theme)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id, team_name;
        """
        cursor.execute(sql, (team.username, team.password, team.team_name, team.school, team.mission_theme))
        new_team = cursor.fetchone()
        conn.commit() 
        return {"message": "Team created successfully!", "team_name": new_team[1]}
    except psycopg2.errors.UniqueViolation: 
        conn.rollback()
        raise HTTPException(status_code=400, detail="Username already exists")
    finally:
        cursor.close()
        conn.close()

@app.post("/login")
def login_team(team: TeamLogin):
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor) 
    
    sql = "SELECT * FROM teams WHERE username = %s AND password = %s;"
    cursor.execute(sql, (team.username, team.password))
    found_team = cursor.fetchone()
    
    cursor.close()
    conn.close()
    
    if found_team:
        return {"message": "Login successful", "team_name": found_team['team_name']}
    else:
        raise HTTPException(status_code=401, detail="Invalid username or password")

@app.get("/teams")
def get_all_teams():
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    
    # THE GHOST DATA TRICK: 
    # If is_published is FALSE, we hide the actual scores and force them to output as NULL. 
    # This prevents the frontend from ever knowing the score exists until Sarah flips the switch.
    sql = """
        SELECT t.username, t.team_name, t.school, 
               CASE WHEN t.is_published THEN t.total_score ELSE NULL END as total_score,
               CASE WHEN t.is_published THEN t.status ELSE 'Pending' END as status,
               CASE WHEN t.is_published THEN t.s_relevance ELSE NULL END as s_relevance,
               CASE WHEN t.is_published THEN t.s_feasibility ELSE NULL END as s_feasibility,
               CASE WHEN t.is_published THEN t.s_innovation ELSE NULL END as s_innovation,
               CASE WHEN t.is_published THEN t.s_logic ELSE NULL END as s_logic,
               CASE WHEN t.is_published THEN t.s_cad ELSE NULL END as s_cad,
               CASE WHEN t.is_published THEN t.s_presentation ELSE NULL END as s_presentation,
               (SELECT COUNT(*) FROM submissions s WHERE s.team_username = t.username) > 0 AS has_submitted
        FROM teams t 
        ORDER BY t.total_score DESC NULLS LAST;
    """
    cursor.execute(sql)
    teams = cursor.fetchall()
    
    cursor.close()
    conn.close()
    return teams

@app.post("/submit")
def submit_mission(submission: MissionSubmit):
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("SELECT id FROM submissions WHERE team_username = %s;", (submission.team_username,))
        if cursor.fetchone():
            raise HTTPException(status_code=400, detail="Team has already submitted.")

        sql = """
            INSERT INTO submissions (team_username, dashboard_url)
            VALUES (%s, %s);
        """
        cursor.execute(sql, (submission.team_username, submission.dashboard_url))
        conn.commit()
        return {"message": "Mission data transmitted successfully!"}
        
    except HTTPException:
        raise 
    except Exception as e:
        conn.rollback()
        print(f"Submission error: {e}")
        raise HTTPException(status_code=500, detail="Failed to submit mission data")
    finally:
        cursor.close()
        conn.close()


# ==========================================
# INSTRUCTOR / JUDGE ENDPOINTS
# ==========================================
@app.post("/judge/register")
def register_judge(judge: JudgeCreate):
    conn = get_db_connection()
    if not conn:
        raise HTTPException(status_code=500, detail="Database connection failed")
    
    cursor = conn.cursor()
    try:
        # Security check: Ensure only valid roles are created
        if judge.role not in ["Standard", "Lead"]:
            raise HTTPException(status_code=400, detail="Invalid role specified.")
            
        sql = """
            INSERT INTO judges (username, password, name, role)
            VALUES (%s, %s, %s, %s)
            RETURNING id, name, role;
        """
        cursor.execute(sql, (judge.username, judge.password, judge.name, judge.role))
        new_judge = cursor.fetchone()
        conn.commit() 
        return {"message": "Judge registered successfully!", "judge_name": new_judge[1], "role": new_judge[2]}
    except psycopg2.errors.UniqueViolation: 
        conn.rollback()
        raise HTTPException(status_code=400, detail="Username already exists")
    except Exception as e:
        conn.rollback()
        print(f"Registration error: {e}")
        raise HTTPException(status_code=500, detail="Failed to register judge")
    finally:
        cursor.close()
        conn.close()


@app.post("/judge/login")
def login_judge(judge: JudgeLogin):
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    
    # We now fetch their role and identity!
    sql = "SELECT username, name, role FROM judges WHERE username = %s AND password = %s;"
    cursor.execute(sql, (judge.username, judge.password))
    found_judge = cursor.fetchone()
    
    cursor.close()
    conn.close()
    
    if found_judge:
        return {
            "message": "Access Granted", 
            "judge_name": found_judge['name'],
            "judge_username": found_judge['username'],
            "role": found_judge['role']
        }
    else:
        raise HTTPException(status_code=401, detail="Invalid administrator credentials")

@app.post("/judge/grade")
def grade_team(grade: GradeSubmit):
    conn = get_db_connection()
    cursor = conn.cursor()
    
    calculated_total = grade.s_relevance + grade.s_feasibility + grade.s_innovation + grade.s_logic + grade.s_cad + grade.s_presentation
    
    try:
        # NEW: 'ON CONFLICT DO UPDATE' allows judges to edit their previous scores!
        sql = """
            INSERT INTO evaluations (team_username, judge_username, s_relevance, s_feasibility, s_innovation, s_logic, s_cad, s_presentation, total_score)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (team_username, judge_username) 
            DO UPDATE SET 
                s_relevance = EXCLUDED.s_relevance,
                s_feasibility = EXCLUDED.s_feasibility,
                s_innovation = EXCLUDED.s_innovation,
                s_logic = EXCLUDED.s_logic,
                s_cad = EXCLUDED.s_cad,
                s_presentation = EXCLUDED.s_presentation,
                total_score = EXCLUDED.total_score;
        """
        cursor.execute(sql, (grade.team_username, grade.judge_username, grade.s_relevance, grade.s_feasibility, grade.s_innovation, grade.s_logic, grade.s_cad, grade.s_presentation, calculated_total))
        conn.commit() 
        return {"message": "Evaluation recorded successfully!"}
    except Exception as e:
        conn.rollback()
        print(f"Error grading team: {e}")
        raise HTTPException(status_code=500, detail="Failed to grade team")
    finally:
        cursor.close()
        conn.close()

#Fetches previous scores to auto-populate the frontend
@app.get("/judge/evaluation/{team_username}/{judge_username}")
def get_evaluation(team_username: str, judge_username: str):
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        sql = "SELECT * FROM evaluations WHERE team_username = %s AND judge_username = %s;"
        cursor.execute(sql, (team_username, judge_username))
        eval_data = cursor.fetchone()
        
        if eval_data:
            return eval_data
        return {} # Return an empty dictionary if they haven't graded this team yet
    except Exception as e:
        print(f"Error fetching past evaluation: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        cursor.close()
        conn.close()

@app.get("/judge/deliberation")
def get_deliberation_data():
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    
    # PostgreSQL handles the heavy lifting of mathematically averaging all scores
    sql = """
        SELECT t.username, t.team_name, t.is_published,
               ROUND(AVG(e.s_relevance)) as avg_rel,
               ROUND(AVG(e.s_feasibility)) as avg_fea,
               ROUND(AVG(e.s_innovation)) as avg_inn,
               ROUND(AVG(e.s_logic)) as avg_log,
               ROUND(AVG(e.s_cad)) as avg_cad,
               ROUND(AVG(e.s_presentation)) as avg_pre,
               COUNT(e.id) as evaluations_count
        FROM teams t
        LEFT JOIN evaluations e ON t.username = e.team_username
        GROUP BY t.username, t.team_name, t.is_published
        ORDER BY t.team_name;
    """
    cursor.execute(sql)
    data = cursor.fetchall()
    
    cursor.close()
    conn.close()
    return data

@app.post("/judge/publish")
def publish_grades(publish: PublishSubmit):
    conn = get_db_connection()
    cursor = conn.cursor()
    
    calculated_total = publish.s_relevance + publish.s_feasibility + publish.s_innovation + publish.s_logic + publish.s_cad + publish.s_presentation
    
    try:
        # The Lead Judge locks in the aggregated scores and flips the switch to True
        sql = """
            UPDATE teams 
            SET s_relevance = %s, s_feasibility = %s, s_innovation = %s, 
                s_logic = %s, s_cad = %s, s_presentation = %s, 
                total_score = %s, status = %s, is_published = TRUE
            WHERE username = %s;
        """
        cursor.execute(sql, (publish.s_relevance, publish.s_feasibility, publish.s_innovation, publish.s_logic, publish.s_cad, publish.s_presentation, calculated_total, publish.status, publish.team_username))
        conn.commit()
        return {"message": "Final grades locked and published to students!"}
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail="Failed to publish grades")
    finally:
        cursor.close()
        conn.close()

@app.post("/judge/unlock")
def unlock_grades(unlock: UnlockSubmit):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        # Reverts the visibility lock and resets the flight status
        sql = """
            UPDATE teams 
            SET is_published = FALSE, status = 'Pending'
            WHERE username = %s;
        """
        cursor.execute(sql, (unlock.team_username,))
        conn.commit()
        return {"message": "Scores unlocked successfully!"}
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail="Failed to unlock grades")
    finally:
        cursor.close()
        conn.close()


@app.get("/judge/team/{username}")
def get_team_details(username: str):
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    
    try:
        cursor.execute("SELECT username, team_name, school, mission_theme FROM teams WHERE username = %s;", (username,))
        team_info = cursor.fetchone()
        
        if not team_info:
            raise HTTPException(status_code=404, detail="Team not found")
            
        cursor.execute("SELECT dashboard_url, submitted_at FROM submissions WHERE team_username = %s ORDER BY submitted_at DESC LIMIT 1;", (username,))
        submission_info = cursor.fetchone()
        
        return {
            "team": team_info,
            "submission": submission_info
        }
    except Exception as e:
        print(f"Error fetching details: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        cursor.close()
        conn.close()