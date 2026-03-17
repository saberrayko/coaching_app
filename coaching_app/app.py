from flask import Flask, render_template, request, redirect, url_for, session, flash
from db import get_db_connection
import hashlib

# Initialize Flask app
app = Flask(__name__)
app.secret_key = "supersecretkey"

# Function to hash passwords
def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()

# route for rendering home page html
@app.route('/')
def home():
    return render_template('home.html')

# route for rendering the register choice page html
@app.route('/register')
def register_choice():
    return render_template('register_choice.html')

# -------------------------
# Auth + Landing
# -------------------------

# route to login
@app.route("/login/<role>", methods=["GET", "POST"])
def login(role):
    if role not in ("admin", "coach", "athlete"):
        return redirect(url_for("home"))

    if request.method == "POST":
        email = request.form["email"].strip().lower()
        password = hash_password(request.form["password"])
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("""
            SELECT user_id, name, email, role
            FROM users
            WHERE email=%s AND password_hash=%s AND role=%s
        """, (email, password, role))
        user = cur.fetchone()
        cur.close(); conn.close()

        if not user:
            return render_template("login.html", role=role, error="Invalid credentials.")
        session["user_id"] = user["user_id"]
        session["name"] = user["name"]
        session["role"] = user["role"]
        return redirect(url_for("dashboard"))

    return render_template("login.html", role=role)

# route to register your role either coach or athlete
@app.route("/register/<role>", methods=["GET", "POST"])
def register(role):
    if role not in ("coach", "athlete"):
        return redirect(url_for("home"))

    if request.method == "POST":
        name = request.form["name"].strip()
        email = request.form["email"].strip().lower()
        password = hash_password(request.form["password"])
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO users (user_id, name, email, password_hash, role)
            VALUES (gen_random_uuid(), %s, %s, %s, %s)
            RETURNING user_id
        """, (name, email, password, role))
        uid = cur.fetchone()["user_id"]

        # create empty role profile if desired
        if role == "coach":
            cur.execute("""
                INSERT INTO coach_profile (coach_id, expertise, bio, availability, rating_avg)
                VALUES (%s, '', '', '', 0)
            """, (uid,))
        else:
            cur.execute("""
                INSERT INTO athlete_profile (athlete_id, age, gender, fitness_level, goals, preferred_sports, injury_history, rating_avg)
                VALUES (%s, NULL, NULL, 'beginner', '', ARRAY[]::text[], '', 0)
            """, (uid,))

        conn.commit()
        cur.close(); conn.close()
        flash(f"Registered successfully as {role.capitalize()}! Please log in.")
        return redirect(url_for("login", role=role))

    return render_template("register.html", role=role)

# route to dashboard depending on what role is logged in admin, coach, or athlete.
@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return redirect(url_for("home"))
    role = session["role"]
    if role == "admin":
        return redirect(url_for("admin_dashboard"))
    if role == "coach":
        return redirect(url_for("coach_dashboard"))
    if role == "athlete":
        return redirect(url_for("athlete_dashboard"))
    return render_template("dashboard.html", name=session.get("name"), role=role)

# -------------------------
# ADMIN
# -------------------------

# require admin to check for admin priviledge for logging in
def require_admin():
    return "user_id" in session and session.get("role") == "admin"

# route to the admin dashboard where they can see all users as well as sessions
@app.route("/admin_dashboard")
def admin_dashboard():
    if not require_admin():
        return redirect(url_for("login", role="admin"))

    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT user_id, name, email, role FROM users ORDER BY role, name;")
    users = cur.fetchall()

    cur.execute("""
        SELECT s.session_id, s.title, s.description, s.date_time, s.price, s.duration, s.max_participants,
               u.name AS coach_name
        FROM training_session s
        JOIN users u ON u.user_id = s.coach_id
        ORDER BY s.date_time DESC;
    """)
    sessions = cur.fetchall()
    cur.close(); conn.close()
    return render_template("admin_dashboard.html", users=users, sessions=sessions)
# route for admin to edit/update users 
@app.route("/admin/edit_user/<uuid:user_id>", methods=["GET", "POST"])
def admin_edit_user(user_id):
    if not require_admin():
        return redirect(url_for("login", role="admin"))

    conn = get_db_connection()
    cur = conn.cursor()

    # Fetch basic user info
    cur.execute("SELECT user_id, name, email, role FROM users WHERE user_id=%s", (str(user_id),))
    user = cur.fetchone()

    if not user:
        flash("User not found.")
        return redirect(url_for("admin_dashboard"))

    # ==============================
    # ----- HANDLE POST SUBMIT -----
    # ==============================
    if request.method == "POST":
        name = request.form["name"].strip()
        email = request.form["email"].strip().lower()
        role = request.form["role"]

        # Update the core user table
        cur.execute("""
            UPDATE users 
            SET name=%s, email=%s, role=%s 
            WHERE user_id=%s
        """, (name, email, role, str(user_id)))

        # -----------------------------
        # UPDATE ATHLETE PROFILE
        # -----------------------------
        if role == "athlete":

            age = request.form.get("age")
            gender = request.form.get("gender")
            fitness_level = request.form.get("fitness_level")
            goals = request.form.get("goals")
            preferred_sports = request.form.get("preferred_sports", "").split(",")
            preferred_sports = [s.strip() for s in preferred_sports if s.strip()]
            injury_history = request.form.get("injury_history")

            cur.execute("""
                INSERT INTO athlete_profile 
                (athlete_id, age, gender, fitness_level, goals, preferred_sports, injury_history)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (athlete_id)
                DO UPDATE SET 
                    age = EXCLUDED.age,
                    gender = EXCLUDED.gender,
                    fitness_level = EXCLUDED.fitness_level,
                    goals = EXCLUDED.goals,
                    preferred_sports = EXCLUDED.preferred_sports,
                    injury_history = EXCLUDED.injury_history
            """, (str(user_id), age, gender, fitness_level, goals, preferred_sports, injury_history))

        # -----------------------------
        # UPDATE COACH PROFILE
        # -----------------------------
        elif role == "coach":

            expertise = request.form.get("expertise")
            bio = request.form.get("bio")
            availability = request.form.get("availability")

            cur.execute("""
                INSERT INTO coach_profile (coach_id, expertise, bio, availability)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (coach_id)
                DO UPDATE SET 
                    expertise = EXCLUDED.expertise,
                    bio = EXCLUDED.bio,
                    availability = EXCLUDED.availability
            """, (str(user_id), expertise, bio, availability))

        conn.commit()
        cur.close(); conn.close()
        flash("User updated successfully!")
        return redirect(url_for("admin_dashboard"))

    # ==============================
    # LOAD PROFILE FOR DISPLAY
    # ==============================

    profile = None

    if user["role"] == "coach":
        cur.execute("SELECT * FROM coach_profile WHERE coach_id=%s", (str(user_id),))
        profile = cur.fetchone()

    elif user["role"] == "athlete":
        cur.execute("SELECT * FROM athlete_profile WHERE athlete_id=%s", (str(user_id),))
        profile = cur.fetchone()

    cur.close(); conn.close()

    return render_template("admin_edit_user.html", user=user, profile=profile)


# route to delete users for admin
@app.route("/admin/delete_user/<uuid:user_id>", methods=["POST"])
def admin_delete_user(user_id):
    if not require_admin():
        return redirect(url_for("login", role="admin"))
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM users WHERE user_id=%s", (str(user_id),))
    conn.commit()
    cur.close(); conn.close()
    flash("User deleted.")
    return redirect(url_for("admin_dashboard"))

# route for admin to edit sessions created by coaches
@app.route("/admin/edit_session/<uuid:session_id>", methods=["GET", "POST"])
def admin_edit_session(session_id):
    if not require_admin():
        return redirect(url_for("login", role="admin"))
    conn = get_db_connection()
    cur = conn.cursor()
    if request.method == "POST":
        title = request.form["title"].strip()
        description = request.form["description"]
        date_time = request.form["date_time"]  # yyyy-mm-ddThh:mm
        duration = request.form.get("duration") or None
        price = request.form.get("price") or None
        max_participants = request.form.get("max_participants") or 1

        cur.execute("""
            UPDATE training_session
            SET title=%s, description=%s, date_time=%s, duration=%s, price=%s, max_participants=%s
            WHERE session_id=%s
        """, (title, description, date_time.replace("T"," "), duration, price, max_participants, (str(session_id),)))
        conn.commit()
        cur.close(); conn.close()
        flash("Session updated.")
        return redirect(url_for("admin_dashboard"))

    cur.execute("""
        SELECT session_id, title, description, date_time, duration, price, max_participants
        FROM training_session WHERE session_id=%s
    """, (str(session_id),))
    s = cur.fetchone()
    cur.close(); conn.close()
    return render_template("admin_edit_session.html", s=s)

# route for admin to delete any sessions created by coaches
@app.route("/admin/delete_session/<uuid:session_id>", methods=["POST"])
def admin_delete_session(session_id):
    if not require_admin():
        return redirect(url_for("login", role="admin"))
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM training_session WHERE session_id=%s", (str(session_id),))
    conn.commit()
    cur.close(); conn.close()
    flash("Session deleted.")
    return redirect(url_for("admin_dashboard"))

# -------------------------
# COACH
# -------------------------

# function to check role is coach while logging in and during session
def require_coach():
    return "user_id" in session and session.get("role") == "coach"

# route for coaches dashboard where they can view their created sessions, booked sessions, and feedback from athletes
@app.route("/coach_dashboard")
def coach_dashboard():
    if not require_coach():
        return redirect(url_for("login", role="coach"))
    coach_id = session["user_id"]
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT s.session_id, s.title, s.description, s.date_time, s.duration, s.price, s.max_participants
        FROM training_session s
        WHERE s.coach_id=%s
        ORDER BY s.date_time DESC
    """, (coach_id,))
    my_sessions = cur.fetchall()

    # booked sessions for this coach
    cur.execute("""
        SELECT s.session_id, s.title, s.date_time, b.status, u.name AS athlete_name
        FROM booking b
        JOIN training_session s ON s.session_id = b.session_id
        JOIN users u ON u.user_id = b.athlete_id
        WHERE s.coach_id=%s
        ORDER BY s.date_time DESC
    """, (coach_id,))
    booked = cur.fetchall()

    cur.execute("SELECT COUNT(*) FROM feedback WHERE to_user_id=%s AND is_read=FALSE", (coach_id,))
    unread_feedback = cur.fetchone()["count"]

    cur.close(); conn.close()
    return render_template("coach_dashboard.html", my_sessions=my_sessions, booked=booked, unread_feedback=unread_feedback)

# route to edit/update coach profile from coaches dashboard
@app.route('/coach/profile', methods=['GET', 'POST'])
def coach_profile():
    if not require_coach():
        return redirect(url_for("login", role="coach"))

    coach_id = session['user_id']
    conn = get_db_connection()
    cur = conn.cursor()

    if request.method == 'POST':
        expertise = request.form.get('expertise')
        bio = request.form.get('bio')
        availability = request.form.get('availability')  

        cur.execute("""
            INSERT INTO coach_profile (coach_id, expertise, bio, availability)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (coach_id)
            DO UPDATE SET expertise = EXCLUDED.expertise,
                          bio = EXCLUDED.bio,
                          availability = EXCLUDED.availability
        """, (str(coach_id), expertise, bio, availability))
        conn.commit()
        cur.close(); conn.close()
        flash("Profile updated successfully!")
        return redirect(url_for('coach_dashboard'))

    cur.execute("SELECT * FROM coach_profile WHERE coach_id = %s", (str(coach_id),))
    profile = cur.fetchone()
    cur.close(); conn.close()

    return render_template('coach_profile.html', profile=profile)

#route to view coach profile from the coaches dashboard
@app.route("/coach/view_profile")
def coach_view_profile():
    if not require_coach():
        return redirect(url_for("login", role="coach"))

    coach_id = session["user_id"]
    conn = get_db_connection()
    cur = conn.cursor()

    cur.execute("""
        SELECT u.name, u.email, cp.expertise, cp.bio, cp.availability
        FROM users u
        LEFT JOIN coach_profile cp ON u.user_id = cp.coach_id
        WHERE u.user_id = %s
    """, (coach_id,))
    profile = cur.fetchone()

    cur.close()
    conn.close()

    return render_template("coach_view_profile.html", profile=profile)

#route to view athletes from coaches dashboard
@app.route("/coach/athletes", methods=["GET", "POST"])
def coach_view_athletes():
    if not require_coach():
        return redirect(url_for("login", role="coach"))

    conn = get_db_connection()
    cur = conn.cursor()

    search_term = None
    filter_level = None
    query = """
        SELECT u.user_id, u.name, u.email, ap.age, ap.gender, ap.fitness_level,
               ap.goals, ap.preferred_sports, ap.injury_history
        FROM users u
        LEFT JOIN athlete_profile ap ON u.user_id = ap.athlete_id
        WHERE u.role = 'athlete'
    """
    params = []

    if request.method == "POST":
        search_term = request.form.get("search", "").strip()
        filter_level = request.form.get("fitness_level")

        # Add filters dynamically
        if search_term:
            query += " AND (u.name ILIKE %s OR ap.goals ILIKE %s OR ap.preferred_sports::text ILIKE %s)"
            params.extend([f"%{search_term}%", f"%{search_term}%", f"%{search_term}%"])

        if filter_level and filter_level != "all":
            query += " AND ap.fitness_level = %s"
            params.append(filter_level)

    query += " ORDER BY u.name ASC"
    cur.execute(query, tuple(params))
    athletes = cur.fetchall()

    cur.close()
    conn.close()

    return render_template(
        "coach_view_athletes.html",
        athletes=athletes,
        search_term=search_term,
        filter_level=filter_level
    )

# route for coaches to create sessions 
@app.route("/coach/create_session", methods=["GET", "POST"])
def create_session():
    if not require_coach():
        return redirect(url_for("login", role="coach"))
    if request.method == "POST":
        coach_id = session["user_id"]
        title = request.form["title"].strip()
        description = request.form["description"]
        date_time = request.form["date_time"]
        duration = request.form.get("duration") or None
        price = request.form.get("price") or 0
        max_participants = request.form.get("max_participants") or 1

        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO training_session (session_id, coach_id, title, description, date_time, duration, price, max_participants)
            VALUES (gen_random_uuid(), %s, %s, %s, %s, %s, %s, %s)
        """, (coach_id, title, description, date_time.replace("T"," "), duration, price, max_participants))
        conn.commit()
        cur.close(); conn.close()
        flash("Session created.")
        return redirect(url_for("coach_dashboard"))
    return render_template("create_session.html")

# route for coaches to edit their sessions they create
@app.route("/coach/edit_session/<uuid:session_id>", methods=["GET", "POST"])
def coach_edit_session(session_id):
    if not require_coach():
        return redirect(url_for("login", role="coach"))
    coach_id = session["user_id"]
    conn = get_db_connection()
    cur = conn.cursor()
    if request.method == "POST":
        title = request.form["title"].strip()
        description = request.form["description"]
        date_time = request.form["date_time"]
        duration = request.form.get("duration") or None
        price = request.form.get("price") or None
        max_participants = request.form.get("max_participants") or 1

        cur.execute("""
            UPDATE training_session
            SET title=%s, description=%s, date_time=%s, duration=%s, price=%s, max_participants=%s
            WHERE session_id=%s AND coach_id=%s
        """, (title, description, date_time.replace("T"," "), duration, price, max_participants, str(session_id), str(coach_id)))
        conn.commit()
        cur.close(); conn.close()
        flash("Session updated.")
        return redirect(url_for("coach_dashboard"))

    cur.execute("""
        SELECT session_id, title, description, date_time, duration, price, max_participants
        FROM training_session
        WHERE session_id=%s AND coach_id=%s
    """, (str(session_id), str(coach_id)))
    s = cur.fetchone()
    cur.close(); conn.close()
    return render_template("coach_edit_session.html", s=s)

# route for coaches to leave feedback for athletes once sessions are booked / completed
@app.route("/coach/leave_feedback/<uuid:session_id>", methods=["GET", "POST"])
def leave_feedback_coach(session_id):
    if not require_coach():
        return redirect(url_for("login", role="coach"))
    coach_id = session["user_id"]
    conn = get_db_connection()
    cur = conn.cursor()

    # Find athlete booked to that session (simple case: 1 athlete per session)
    cur.execute("""
        SELECT b.athlete_id, s.title
        FROM booking b
        JOIN training_session s ON s.session_id = b.session_id
        WHERE b.session_id=%s
        LIMIT 1
    """, (str(session_id),))
    info = cur.fetchone()

    if request.method == "POST":
        rating = int(request.form["rating"])
        comment = request.form["comment"]
        cur.execute("""
            INSERT INTO feedback (feedback_id, session_id, from_user_id, to_user_id, rating, comment)
            VALUES (gen_random_uuid(), %s, %s, %s, %s, %s)
        """, (str(session_id), str(coach_id), info["athlete_id"], rating, comment))
        conn.commit()
        cur.close(); conn.close()
        flash("Feedback submitted.")
        return redirect(url_for("coach_dashboard"))

    cur.close(); conn.close()
    return render_template("leave_feedback_coach.html", session_id=session_id, title=info["title"] if info else "Session", athlete_id=info["athlete_id"] if info else None)

@app.route("/coach/feedback")
def coach_feedback():
    if not require_coach():
        return redirect(url_for("login", role="coach"))

    coach_id = session["user_id"]
    conn = get_db_connection()
    cur = conn.cursor()

    # Fetch all feedback for this coach
    cur.execute("""
        SELECT f.feedback_id, f.session_id, f.rating, f.comment, f.created_at, f.is_read,
               s.title AS session_title, u.name AS athlete_name
        FROM feedback f
        JOIN training_session s ON f.session_id = s.session_id
        JOIN users u ON f.from_user_id = u.user_id
        WHERE f.to_user_id = %s
        ORDER BY f.created_at DESC
    """, (coach_id,))
    feedback = cur.fetchall()

    # Mark all as read
    cur.execute("UPDATE feedback SET is_read = TRUE WHERE to_user_id = %s", (coach_id,))
    conn.commit()

    cur.close(); conn.close()

    return render_template("coach_feedback.html", feedback=feedback)


# -------------------------
# ATHLETE
# -------------------------

# function to check athlete role while logging in
def require_athlete():
    return "user_id" in session and session.get("role") == "athlete"

# route to the athlete dashboard where athletes can see the available sessions, see their booked sessions as well as their feedback received from coaches
@app.route("/athlete_dashboard")
def athlete_dashboard():
    if not require_athlete():
        return redirect(url_for("login", role="athlete"))
    athlete_id = session["user_id"]
    conn = get_db_connection()
    cur = conn.cursor()

    # Available sessions (not yet booked by this athlete, future-ish)
    cur.execute("""
        SELECT s.session_id, s.title, s.description, s.date_time, s.price, u.name AS coach_name
        FROM training_session s
        JOIN users u ON u.user_id = s.coach_id
        WHERE s.session_id NOT IN (
            SELECT session_id FROM booking WHERE athlete_id=%s
        )
        ORDER BY s.date_time
    """, (athlete_id,))
    available = cur.fetchall()

    # My bookings
    cur.execute("""
        SELECT s.session_id, s.title, s.date_time, b.status, u.name AS coach_name
        FROM booking b
        JOIN training_session s ON s.session_id = b.session_id
        JOIN users u ON u.user_id = s.coach_id
        WHERE b.athlete_id=%s
        ORDER BY s.date_time DESC
    """, (athlete_id,))
    booked = cur.fetchall()

    cur.execute("SELECT COUNT(*) FROM feedback WHERE to_user_id=%s AND is_read=FALSE", (athlete_id,))
    unread_feedback = cur.fetchone()["count"]

    cur.close(); conn.close()
    return render_template("athlete_dashboard.html", available=available, booked=booked, unread_feedback=unread_feedback)

# route to for athletes to edit their profile
@app.route('/athlete/profile', methods=['GET', 'POST'])
def athlete_profile():
    if not require_athlete():
        return redirect(url_for("login", role="athlete"))

    athlete_id = session['user_id']
    conn = get_db_connection()
    cur = conn.cursor()
    #insert athlete information input by athlete into database
    if request.method == 'POST':
        age = request.form.get('age')
        gender = request.form.get('gender')
        fitness_level = request.form.get('fitness_level')
        goals = request.form.get('goals')
        preferred_sports = request.form.get('preferred_sports').split(',')
        injury_history = request.form.get('injury_history')
        
        cur.execute("""
            INSERT INTO athlete_profile (athlete_id, age, gender, fitness_level, goals, preferred_sports, injury_history)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (athlete_id)
            DO UPDATE SET age = EXCLUDED.age,
                          gender = EXCLUDED.gender,
                          fitness_level = EXCLUDED.fitness_level,
                          goals = EXCLUDED.goals,
                          preferred_sports = EXCLUDED.preferred_sports,
                          injury_history = EXCLUDED.injury_history
        """, (str(athlete_id), age, gender, fitness_level, goals, preferred_sports, injury_history))
        conn.commit()
        cur.close(); conn.close()
        flash("Profile updated!")
        return redirect(url_for('athlete_dashboard'))
    # fetch profile information 
    cur.execute("SELECT * FROM athlete_profile WHERE athlete_id = %s", (str(athlete_id),))
    profile = cur.fetchone()
    cur.close(); conn.close()

    return render_template('athlete_profile.html', profile=profile)

# route for athletes to view their profiles
@app.route("/athlete/view_profile")
def athlete_view_profile():
    if not require_athlete():
        return redirect(url_for("login", role="athlete"))

    athlete_id = session["user_id"]
    conn = get_db_connection()
    cur = conn.cursor()
    # get athlete profile information 
    cur.execute("""
        SELECT u.name, u.email, ap.age, ap.gender, ap.fitness_level, ap.goals, ap.preferred_sports, ap.injury_history
        FROM users u
        LEFT JOIN athlete_profile ap ON u.user_id = ap.athlete_id
        WHERE u.user_id = %s
    """, (str(athlete_id),))
    profile = cur.fetchone()

    cur.close()
    conn.close()

    return render_template("athlete_view_profile.html", profile=profile)

# route for athletes to search coaches
@app.route("/athlete/search_coaches", methods=["GET", "POST"])
def search_coaches():
    if not require_athlete():
        return redirect(url_for("login", role="athlete"))

    conn = get_db_connection()
    cur = conn.cursor()

    coaches = []
    if request.method == "POST":
        search_term = "%" + request.form["search"] + "%"
        cur.execute("""
            SELECT u.user_id, u.name, u.email, cp.expertise, cp.bio, cp.availability
            FROM users u
            LEFT JOIN coach_profile cp ON u.user_id = cp.coach_id
            WHERE u.role='coach' AND (u.name ILIKE %s OR cp.expertise ILIKE %s)
        """, (search_term, search_term))
        coaches = cur.fetchall()

    cur.close()
    conn.close()

    return render_template("search_coaches.html", coaches=coaches)

# route for athletes to book sessions made by coaches simulating payment 
@app.route("/athlete/book/<uuid:session_id>", methods=["POST"])
def athlete_book(session_id):
    if not require_athlete():
        return redirect(url_for("login", role="athlete"))

    athlete_id = session["user_id"]
    conn = get_db_connection()
    cur = conn.cursor()

    # Check if athlete already booked this session
    cur.execute("""
        SELECT 1 FROM booking
        WHERE session_id = %s AND athlete_id = %s
    """, (str(session_id), str(athlete_id)))
    if cur.fetchone():
        flash("You have already booked this session.")
        cur.close(); conn.close()
        return redirect(url_for("athlete_dashboard"))

    # Count current bookings
    cur.execute("SELECT COUNT(*) AS total FROM booking WHERE session_id = %s", (str(session_id),))
    current_bookings = cur.fetchone()["total"]  # check access by key

    # Get max participants
    cur.execute("SELECT max_participants FROM training_session WHERE session_id = %s", (str(session_id),))
    result = cur.fetchone()
    if not result:
        flash("Session not found.")
        cur.close(); conn.close()
        return redirect(url_for("athlete_dashboard"))

    max_participants = result["max_participants"] or 1  # check access by key

    if current_bookings >= max_participants:
        flash("Sorry, this session is already full.")
        cur.close(); conn.close()
        return redirect(url_for("athlete_dashboard"))

    # Create booking
    cur.execute("""
        INSERT INTO booking (booking_id, session_id, athlete_id, status, payment_id)
        VALUES (gen_random_uuid(), %s, %s, 'confirmed', NULL)
    """, (str(session_id), str(athlete_id)))

    # Create payment
    cur.execute("""
        INSERT INTO payment (payment_id, athlete_id, session_id, amount, method, status)
        SELECT gen_random_uuid(), %s, %s, s.price, 'test', 'success'
        FROM training_session s
        WHERE s.session_id=%s
    """, (str(athlete_id), str(session_id), str(session_id)))

    conn.commit()
    cur.close(); conn.close()

    flash("Session booked successfully! Your payment was processed.")
    return redirect(url_for("athlete_dashboard"))

# route for athletes to leave feedback for coaches after their session or once session is booked
@app.route("/athlete/leave_feedback/<uuid:session_id>", methods=["GET", "POST"])
def leave_feedback_athlete(session_id):
    if not require_athlete():
        return redirect(url_for("login", role="athlete"))
    athlete_id = session["user_id"]
    conn = get_db_connection()
    cur = conn.cursor()

    # get coach to send feedback to
    cur.execute("""
        SELECT s.title, s.coach_id
        FROM training_session s
        WHERE s.session_id=%s
    """, (str(session_id),))
    s = cur.fetchone()

    if request.method == "POST":
        rating = int(request.form["rating"])
        comment = request.form["comment"]
        cur.execute("""
            INSERT INTO feedback (feedback_id, session_id, from_user_id, to_user_id, rating, comment)
            VALUES (gen_random_uuid(), %s, %s, %s, %s, %s)
        """, (str(session_id), str(athlete_id), s["coach_id"], rating, comment))
        conn.commit()
        cur.close(); conn.close()
        flash("Feedback submitted.")
        return redirect(url_for("athlete_dashboard"))

    cur.close(); conn.close()
    return render_template("athlete_feedback.html", title=s["title"] if s else "Session")

@app.route("/athlete/feedback")
def athlete_feedback():
    if not require_athlete():
        return redirect(url_for("login", role="athlete"))

    athlete_id = session["user_id"]
    conn = get_db_connection()
    cur = conn.cursor()

    # Fetch all feedback for this athlete
    cur.execute("""
        SELECT f.feedback_id, f.session_id, f.rating, f.comment, f.created_at, f.is_read,
               s.title AS session_title, u.name AS coach_name
        FROM feedback f
        JOIN training_session s ON f.session_id = s.session_id
        JOIN users u ON f.from_user_id = u.user_id
        WHERE f.to_user_id = %s
        ORDER BY f.created_at DESC
    """, (athlete_id,))
    feedback = cur.fetchall()

    # Mark as read
    cur.execute("UPDATE feedback SET is_read = TRUE WHERE to_user_id = %s", (athlete_id,))
    conn.commit()

    cur.close(); conn.close()

    return render_template("athlete_feedback_page.html", feedback=feedback)

# ==============================================
# ATHLETE: AI COACH RECOMMENDATIONS (BASIC NLP MATCH)
# ==============================================
@app.route('/athlete/recommend_coaches')
def recommend_coaches():
    if not require_athlete():
        return redirect(url_for("login", role="athlete"))

    athlete_id = session['user_id']
    conn = get_db_connection()
    cur = conn.cursor()

    # 1. Get athlete goals and profile
    cur.execute("SELECT goals, fitness_level, preferred_sports FROM athlete_profile WHERE athlete_id=%s", (athlete_id,))
    athlete = cur.fetchone()

    if not athlete:
        flash("Please complete your profile to get personalized coach recommendations.")
        return redirect(url_for('athlete_profile'))

    # 2. Get coaches with expertise and ratings
    cur.execute("""
        SELECT u.user_id, u.name, cp.expertise, cp.bio, cp.rating_avg
        FROM users u
        LEFT JOIN coach_profile cp ON u.user_id = cp.coach_id
        WHERE u.role = 'coach'
    """)
    coaches = cur.fetchall()

    recommendations = []
    for coach in coaches:
        score = 0

        if athlete['goals'] and coach['expertise']:
            coach_keywords = coach['expertise'].lower()
            athlete_goals = athlete['goals'].lower()

            if any(word in coach_keywords for word in athlete_goals.split()):
                score += 5

        if coach.get('rating_avg'):
            score += float(coach['rating_avg']) / 2  # adds up to +2.5

        recommendations.append({
            'coach_id': coach['user_id'],
            'name': coach['name'],
            'expertise': coach['expertise'],
            'bio': coach['bio'],
            'rating': coach['rating_avg'],
            'score': round(score, 2)
        })

    recommendations = sorted(recommendations, key=lambda x: x['score'], reverse=True)


    cur.close(); conn.close()
       
    return render_template('recommend_coaches.html', 
                           recommendations=recommendations, 
                           athlete=athlete)

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('home'))

if __name__ == '__main__':
    app.run(host="0.0.0.0", port= 5000)