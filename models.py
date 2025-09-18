from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import UserMixin
from datetime import datetime, timedelta

db = SQLAlchemy()

class User(UserMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    is_manager = db.Column(db.Boolean, default=False)
    is_admin = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_login = db.Column(db.DateTime)
    is_active = db.Column(db.Boolean, default=True)
    
    # Relation avec Employee
    employee = db.relationship("Employee", back_populates="user", uselist=False, cascade="all, delete-orphan")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def update_last_login(self):
        self.last_login = datetime.utcnow()
        db.session.commit()
    
    def __repr__(self):
        return f'<User {self.username}>'

class Employee(db.Model):
    __tablename__ = "employees"
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(100), nullable=False)
    position = db.Column(db.String(100), nullable=True)
    phone = db.Column(db.String(20), nullable=True)
    hire_date = db.Column(db.Date, default=datetime.utcnow().date)
    is_active = db.Column(db.Boolean, default=True)
    notes = db.Column(db.Text, nullable=True)
    
    # Relation avec User
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), unique=True, nullable=True)
    user = db.relationship("User", back_populates="employee")
    
    # Relations avec les assignations
    assignments = db.relationship("Assignment", back_populates="employee", cascade="all, delete-orphan")
    
    @property
    def current_assignments(self):
        """Assignations actuelles de l'employé"""
        now = datetime.utcnow()
        return Assignment.query.filter(
            Assignment.employee_id == self.id,
            Assignment.start <= now,
            Assignment.end >= now
        ).all()
    
    @property
    def upcoming_assignments(self):
        """Prochaines assignations de l'employé"""
        now = datetime.utcnow()
        return Assignment.query.filter(
            Assignment.employee_id == self.id,
            Assignment.start > now
        ).order_by(Assignment.start).limit(5).all()
    
    def get_assignments_for_period(self, start_date, end_date):
        """Récupérer les assignations pour une période donnée"""
        return Assignment.query.filter(
            Assignment.employee_id == self.id,
            Assignment.start >= start_date,
            Assignment.end <= end_date
        ).all()
    
    def has_conflict(self, start_time, end_time, exclude_assignment_id=None):
        """Vérifier s'il y a un conflit d'horaire"""
        query = Assignment.query.filter(
            Assignment.employee_id == self.id,
            Assignment.start < end_time,
            Assignment.end > start_time
        )
        
        if exclude_assignment_id:
            query = query.filter(Assignment.id != exclude_assignment_id)
        
        return query.first() is not None
    
    def __repr__(self):
        return f'<Employee {self.full_name}>'

class Shift(db.Model):
    __tablename__ = "shifts"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), nullable=False)
    color = db.Column(db.String(20), default="#3788d8")
    start_time = db.Column(db.String(5), default="08:00")  # Format HH:MM
    end_time = db.Column(db.String(5), default="16:00")    # Format HH:MM
    employees_needed = db.Column(db.Integer, default=1)
    description = db.Column(db.Text, nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relations avec les assignations
    assignments = db.relationship("Assignment", back_populates="shift", cascade="all, delete-orphan")
    
    @property
    def duration_hours(self):
        """Calculer la durée en heures"""
        try:
            start = datetime.strptime(self.start_time, "%H:%M")
            end = datetime.strptime(self.end_time, "%H:%M")
            
            # Gérer le cas où le shift passe minuit
            if end < start:
                end += timedelta(days=1)
            
            duration = end - start
            return duration.total_seconds() / 3600
        except:
            return 8  # Valeur par défaut
    
    @property
    def current_assignments(self):
        """Assignations actuelles pour ce shift"""
        now = datetime.utcnow()
        return Assignment.query.filter(
            Assignment.shift_id == self.id,
            Assignment.start <= now,
            Assignment.end >= now
        ).all()
    
    def get_assignments_for_date(self, target_date):
        """Récupérer les assignations pour une date donnée"""
        start_of_day = datetime.combine(target_date, datetime.min.time())
        end_of_day = datetime.combine(target_date, datetime.max.time())
        
        return Assignment.query.filter(
            Assignment.shift_id == self.id,
            Assignment.start >= start_of_day,
            Assignment.start <= end_of_day
        ).all()
    
    def is_fully_staffed(self, target_date):
        """Vérifier si le shift est complètement staffé pour une date"""
        assignments = self.get_assignments_for_date(target_date)
        return len(assignments) >= self.employees_needed
    
    def __repr__(self):
        return f'<Shift {self.name}>'

class Assignment(db.Model):
    __tablename__ = "assignments"
    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id"), nullable=False)
    shift_id = db.Column(db.Integer, db.ForeignKey("shifts.id"), nullable=False)
    start = db.Column(db.DateTime, nullable=False)
    end = db.Column(db.DateTime, nullable=False)
    status = db.Column(db.String(20), default="scheduled")  # scheduled, completed, cancelled, no_show
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    
    # Relations
    employee = db.relationship("Employee", back_populates="assignments")
    shift = db.relationship("Shift", back_populates="assignments")
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    
    @property
    def duration_hours(self):
        """Durée de l'assignation en heures"""
        duration = self.end - self.start
        return duration.total_seconds() / 3600
    
    @property
    def is_current(self):
        """Vérifier si l'assignation est en cours"""
        now = datetime.utcnow()
        return self.start <= now <= self.end
    
    @property
    def is_upcoming(self):
        """Vérifier si l'assignation est à venir"""
        return self.start > datetime.utcnow()
    
    @property
    def is_past(self):
        """Vérifier si l'assignation est passée"""
        return self.end < datetime.utcnow()
    
    def as_fullcalendar(self):
        """Convertir en format FullCalendar"""
        return {
            "id": self.id,
            "title": f"{self.shift.name} - {self.employee.full_name}",
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "color": self.shift.color,
            "extendedProps": {
                "employee_id": self.employee_id,
                "shift_id": self.shift_id,
                "status": self.status,
                "notes": self.notes,
                "duration": self.duration_hours
            }
        }
    
    def check_conflicts(self):
        """Vérifier les conflits avec d'autres assignations du même employé"""
        conflicts = Assignment.query.filter(
            Assignment.employee_id == self.employee_id,
            Assignment.id != self.id,
            Assignment.start < self.end,
            Assignment.end > self.start
        ).all()
        
        return conflicts
    
    def __repr__(self):
        return f'<Assignment {self.employee.full_name} - {self.shift.name} ({self.start.strftime("%d/%m %H:%M")})'

# Fonctions utilitaires pour les requêtes communes

def get_assignments_for_week(start_date):
    """Récupérer toutes les assignations pour une semaine"""
    end_date = start_date + timedelta(days=7)
    return Assignment.query.filter(
        Assignment.start >= start_date,
        Assignment.start < end_date
    ).order_by(Assignment.start).all()

def get_conflicts():
    """Récupérer tous les conflits d'assignation"""
    conflicts = []
    assignments = Assignment.query.filter(Assignment.status == 'scheduled').all()
    
    for assignment in assignments:
        assignment_conflicts = assignment.check_conflicts()
        if assignment_conflicts:
            conflicts.append({
                'assignment': assignment,
                'conflicts': assignment_conflicts
            })
    
    return conflicts

def get_understaffed_shifts(target_date):
    """Récupérer les shifts sous-staffés pour une date"""
    understaffed = []
    shifts = Shift.query.filter(Shift.is_active == True).all()
    
    for shift in shifts:
        if not shift.is_fully_staffed(target_date):
            assigned_count = len(shift.get_assignments_for_date(target_date))
            understaffed.append({
                'shift': shift,
                'needed': shift.employees_needed,
                'assigned': assigned_count,
                'missing': shift.employees_needed - assigned_count
            })
    
    return understaffed