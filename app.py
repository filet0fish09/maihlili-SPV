from flask import Flask, render_template, request, redirect, url_for, jsonify
from models import db, User, Employee, Shift, Assignment
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from datetime import datetime
import os
from urllib.parse import urlparse  # AJOUT

app = Flask(__name__)

# AJOUT DE CETTE SECTION ICI
if os.environ.get('DATABASE_URL'):
    # Production avec PostgreSQL
    app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL')
else:
    # Développement avec SQLite
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///planning.db'

# Puis le reste de la configuration existante
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "devsecret")
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get("DATABASE_URL", "sqlite:///planning.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "devsecret")
db.init_app(app)

login_manager = LoginManager()
login_manager.login_view = "login"
login_manager.init_app(app)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# --- Auth ---

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form["username"]
        email = request.form["email"]
        password = request.form["password"]
        role = request.form.get("role", "employee")
        
        # Déterminer le statut manager selon le rôle
        is_manager = role in ["manager", "admin"]
        is_admin = role == "admin"

        if User.query.filter_by(email=email).first():
            return "Email déjà utilisé", 400
        
        if User.query.filter_by(username=username).first():
            return "Nom d'utilisateur déjà utilisé", 400

        user = User(username=username, email=email, is_manager=is_manager)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()

        # Créer l'employé associé
        emp = Employee(full_name=username, user=user)
        if role == "admin":
            emp.position = "Administrateur"
        elif role == "manager":
            emp.position = "Manager"
        else:
            emp.position = "Employé"
            
        db.session.add(emp)
        db.session.commit()
        
        return redirect(url_for("login"))

    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username")
        email = request.form.get("email")
        password = request.form["password"]
        
        # Chercher par username ou email
        user = None
        if username:
            user = User.query.filter_by(username=username).first()
        elif email:
            user = User.query.filter_by(email=email).first()
            
        if user and user.check_password(password):
            login_user(user)
            return redirect(url_for("index"))
        return "Nom d'utilisateur/email ou mot de passe incorrect", 400
    return render_template("login.html")

@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))

# --- Planning ---

@app.route("/")
@login_required
def index():
    total_employees = Employee.query.count()
    total_shifts_today = Shift.query.count()
    total_hours = sum([8 for s in Shift.query.all()])  # 8h par shift par défaut
    conflicts = 0
    
    return render_template("index.html", 
                         total_employees=total_employees,
                         total_shifts_today=total_shifts_today,
                         total_hours=total_hours,
                         conflicts=conflicts)

@app.get("/api/events")
@login_required
def api_events():
    start_str = request.args.get("start")
    end_str = request.args.get("end")
    q = Assignment.query

    if not current_user.is_manager:
        emp = current_user.employee
        if emp:
            q = q.filter(Assignment.employee_id == emp.id)

    if start_str:
        q = q.filter(Assignment.end >= datetime.fromisoformat(start_str.replace("Z", "+00:00")))
    if end_str:
        q = q.filter(Assignment.start <= datetime.fromisoformat(end_str.replace("Z", "+00:00")))

    events = [a.as_fullcalendar() for a in q.all()]
    return jsonify(events)

# --- APIs pour Employés ---

@app.route("/api/employees", methods=["GET"])
@login_required
def api_employees():
    """Récupérer la liste des employés"""
    employees = Employee.query.all()
    return jsonify([{
        'id': emp.id,
        'full_name': emp.full_name,
        'position': emp.position,
        'email': emp.user.email if emp.user else None
    } for emp in employees])

@app.route("/api/employees", methods=["POST"])
@login_required
def create_employee():
    """Créer un nouvel employé"""
    if not current_user.is_manager:
        return jsonify({"success": False, "error": "Accès refusé"}), 403
    
    try:
        full_name = request.form.get("full_name")
        position = request.form.get("position", "")
        email = request.form.get("email")
        
        if not full_name:
            return jsonify({"success": False, "error": "Le nom est obligatoire"}), 400
        
        # Créer l'employé
        employee = Employee(full_name=full_name, position=position or None)
        
        # Si un email est fourni, créer un utilisateur associé
        if email:
            if User.query.filter_by(email=email).first():
                return jsonify({"success": False, "error": "Email déjà utilisé"}), 400
            
            user = User(
                username=full_name.lower().replace(" ", ""),
                email=email,
                is_manager=False
            )
            user.set_password("password123")  # Mot de passe par défaut
            db.session.add(user)
            db.session.commit()
            
            employee.user_id = user.id
        
        db.session.add(employee)
        db.session.commit()
        
        return jsonify({"success": True, "id": employee.id})
        
    except Exception as e:
        print(f"Erreur: {str(e)}")
        return jsonify({"success": False, "error": "Erreur lors de la création"}), 500

@app.route("/api/employees/<int:employee_id>", methods=["PUT"])
@login_required
def update_employee(employee_id):
    """Modifier un employé"""
    if not current_user.is_manager:
        return jsonify({"success": False, "error": "Accès refusé"}), 403
    
    try:
        employee = Employee.query.get_or_404(employee_id)
        
        full_name = request.form.get("full_name")
        position = request.form.get("position", "")
        
        if not full_name:
            return jsonify({"success": False, "error": "Le nom est obligatoire"}), 400
        
        employee.full_name = full_name
        employee.position = position or None
        
        db.session.commit()
        return jsonify({"success": True})
        
    except Exception as e:
        print(f"Erreur: {str(e)}")
        return jsonify({"success": False, "error": "Erreur lors de la modification"}), 500

@app.route("/api/employees/<int:employee_id>", methods=["DELETE"])
@login_required
def delete_employee(employee_id):
    """Supprimer un employé"""
    if not current_user.is_manager:
        return jsonify({"success": False, "error": "Accès refusé"}), 403
    
    try:
        employee = Employee.query.get_or_404(employee_id)
        
        # Vérifier s'il a des assignations
        assignments_count = Assignment.query.filter_by(employee_id=employee_id).count()
        if assignments_count > 0:
            return jsonify({
                "success": False, 
                "error": f"Impossible de supprimer : {assignments_count} assignation(s) liée(s)"
            }), 400
        
        # Supprimer l'utilisateur associé si il existe
        if employee.user:
            db.session.delete(employee.user)
        
        db.session.delete(employee)
        db.session.commit()
        
        return jsonify({"success": True})
        
    except Exception as e:
        print(f"Erreur: {str(e)}")
        return jsonify({"success": False, "error": "Erreur lors de la suppression"}), 500

# --- APIs pour Shifts ---

@app.route("/api/shifts", methods=["GET"])
@login_required
def api_shifts():
    """Récupérer la liste des shifts"""
    shifts = Shift.query.all()
    return jsonify([{
        'id': shift.id,
        'name': shift.name,
        'color': shift.color,
        'start_time': getattr(shift, 'start_time', '08:00'),
        'end_time': getattr(shift, 'end_time', '16:00')
    } for shift in shifts])

@app.route("/api/shifts", methods=["POST"])
@login_required
def create_shift():
    """Créer un nouveau shift"""
    if not current_user.is_manager:
        return jsonify({"success": False, "error": "Accès refusé"}), 403
    
    try:
        name = request.form.get("name")
        color = request.form.get("color", "#3788d8")
        start_time = request.form.get("start_time", "08:00")
        end_time = request.form.get("end_time", "16:00")
        
        if not name:
            return jsonify({"success": False, "error": "Le nom est obligatoire"}), 400
        
        shift = Shift(name=name, color=color)
        # Note: start_time et end_time ne sont pas dans le modèle actuel
        # Vous devrez les ajouter au modèle Shift si nécessaire
        
        db.session.add(shift)
        db.session.commit()
        
        return jsonify({"success": True, "id": shift.id})
        
    except Exception as e:
        print(f"Erreur: {str(e)}")
        return jsonify({"success": False, "error": "Erreur lors de la création"}), 500

@app.route("/api/shifts/<int:shift_id>", methods=["PUT"])
@login_required
def update_shift(shift_id):
    """Modifier un shift"""
    if not current_user.is_manager:
        return jsonify({"success": False, "error": "Accès refusé"}), 403
    
    try:
        shift = Shift.query.get_or_404(shift_id)
        
        name = request.form.get("name")
        color = request.form.get("color")
        
        if not name:
            return jsonify({"success": False, "error": "Le nom est obligatoire"}), 400
        
        shift.name = name
        if color:
            shift.color = color
            
        db.session.commit()
        return jsonify({"success": True})
        
    except Exception as e:
        print(f"Erreur: {str(e)}")
        return jsonify({"success": False, "error": "Erreur lors de la modification"}), 500

@app.route("/api/shifts/<int:shift_id>", methods=["DELETE"])
@login_required
def delete_shift(shift_id):
    """Supprimer un shift"""
    if not current_user.is_manager:
        return jsonify({"success": False, "error": "Accès refusé"}), 403
    
    try:
        shift = Shift.query.get_or_404(shift_id)
        
        # Vérifier s'il a des assignations
        assignments_count = Assignment.query.filter_by(shift_id=shift_id).count()
        if assignments_count > 0:
            return jsonify({
                "success": False, 
                "error": f"Impossible de supprimer : {assignments_count} assignation(s) liée(s)"
            }), 400
        
        db.session.delete(shift)
        db.session.commit()
        
        return jsonify({"success": True})
        
    except Exception as e:
        print(f"Erreur: {str(e)}")
        return jsonify({"success": False, "error": "Erreur lors de la suppression"}), 500

# --- CRUD Employés ---

@app.route("/employees", methods=["GET", "POST"])
@login_required
def show_employees():
    if request.method == "POST" and current_user.is_manager:
        name = request.form["full_name"]
        emp = Employee(full_name=name)
        db.session.add(emp)
        db.session.commit()
        
    employees = Employee.query.all()
    # Ajouter des attributs pour l'affichage
    for e in employees:
        e.avatar = '👤'
        e.role = e.position or 'Employé'
        e.status = 'active'  # Par défaut
    
    return render_template("employees.html", employees=employees)

# --- CRUD Shifts ---

@app.route("/shifts", methods=["GET", "POST"])
@login_required
def show_shifts():
    if request.method == "POST" and current_user.is_manager:
        name = request.form["name"]
        color = request.form.get("color", "#3788d8")
        shift = Shift(name=name, color=color)
        db.session.add(shift)
        db.session.commit()
        
    shifts = Shift.query.all()
    # Ajouter des attributs pour l'affichage
    for s in shifts:
        s.time = "08:00-16:00"  # Par défaut
        s.employees_needed = 3   # Par défaut
        
    return render_template("shifts.html", shifts=shifts)

# --- Assignments ---

@app.route("/assignments", methods=["GET", "POST"])
@login_required
def assignments():
    if request.method == "POST" and current_user.is_manager:
        employee_id = request.form["employee_id"]
        shift_id = request.form["shift_id"]
        start_date = request.form["start_date"]
        start_time = request.form["start_time"]
        end_date = request.form["end_date"]
        end_time = request.form["end_time"]
        
        start = datetime.strptime(f"{start_date} {start_time}", "%Y-%m-%d %H:%M")
        end = datetime.strptime(f"{end_date} {end_time}", "%Y-%m-%d %H:%M")
        
        assignment = Assignment(
            employee_id=employee_id,
            shift_id=shift_id,
            start=start,
            end=end
        )
        db.session.add(assignment)
        db.session.commit()
        
    assignments = Assignment.query.all()
    employees = Employee.query.all()
    shifts = Shift.query.all()
    
    return render_template("assignments.html", 
                         assignments=assignments,
                         employees=employees, 
                         shifts=shifts)

@app.route("/api/assignments", methods=["POST"])
@login_required
def create_assignment():
    if not current_user.is_manager:
        return jsonify({"success": False, "error": "Accès refusé"}), 403
    
    try:
        employee_id = request.form.get("employee_id")
        shift_id = request.form.get("shift_id") 
        start_str = request.form.get("start")
        end_str = request.form.get("end")
        
        if not all([employee_id, shift_id, start_str, end_str]):
            return jsonify({"success": False, "error": "Données manquantes"}), 400
        
        start = datetime.fromisoformat(start_str.replace('T', ' '))
        end = datetime.fromisoformat(end_str.replace('T', ' '))
        
        assignment = Assignment(
            employee_id=int(employee_id),
            shift_id=int(shift_id),
            start=start,
            end=end
        )
        
        db.session.add(assignment)
        db.session.commit()
        
        return jsonify({"success": True})
        
    except Exception as e:
        print(f"Erreur: {str(e)}")
        return jsonify({"success": False, "error": "Erreur lors de la création"}), 500

@app.route("/api/assignments/<int:assignment_id>", methods=["DELETE"])
@login_required
def delete_assignment(assignment_id):
    if not current_user.is_manager:
        return jsonify({"success": False, "error": "Accès refusé"}), 403
    
    assignment = Assignment.query.get_or_404(assignment_id)
    db.session.delete(assignment)
    db.session.commit()
    
    return jsonify({"success": True})

# --- Settings ---

@app.route("/settings")
@login_required
def settings():
    return render_template("settings.html")

# --- Export CSV ---

@app.route("/export/week")
@login_required
def export_week():
    if not current_user.is_manager:
        return "Accès refusé", 403
    import csv
    from io import StringIO
    si = StringIO()
    writer = csv.writer(si)
    writer.writerow(["Employee", "Shift", "Start", "End"])
    for a in Assignment.query.all():
        writer.writerow([a.employee.full_name, a.shift.name, a.start, a.end])
    si.seek(0)
    return si.getvalue(), 200, {'Content-Type': 'text/csv', 'Content-Disposition':'attachment; filename="planning.csv"'}

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    
    # Configuration pour le déploiement
    port = int(os.environ.get('PORT', 5000))
    debug_mode = os.environ.get('FLASK_ENV') != 'production'
    
    app.run(host='0.0.0.0', port=port, debug=debug_mode)