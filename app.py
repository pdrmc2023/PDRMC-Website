import os
from datetime import datetime, timedelta
from functools import wraps
from flask import Flask, g, render_template, request, redirect, url_for, session, flash, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect, generate_csrf
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash, check_password_hash

load_dotenv()

secret_key = os.environ.get("SECRET_KEY")
admin_username = os.environ.get("ADMIN_USERNAME")
admin_email = os.environ.get("ADMIN_EMAIL")
admin_password = os.environ.get("ADMIN_PASSWORD")
if not secret_key or len(secret_key) < 32:
    raise RuntimeError("Set SECRET_KEY in .env to a random value of at least 32 characters.")
if not admin_username or not admin_email or not admin_password or len(admin_password) < 16:
    raise RuntimeError("Set ADMIN_USERNAME, ADMIN_EMAIL, and an ADMIN_PASSWORD of at least 16 characters in .env.")

app = Flask(__name__)
app.config["SECRET_KEY"] = secret_key
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get("DATABASE_URL", "sqlite:///rehab_center.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("SESSION_COOKIE_SECURE", "true").lower() == "true"
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(minutes=30)
app.config["WTF_CSRF_TIME_LIMIT"] = 3600
db = SQLAlchemy(app)
csrf = CSRFProtect(app)

@app.after_request
def add_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response

class Admin(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Service(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(255), nullable=False)
    short_description = db.Column(db.Text, nullable=False)
    detailed_description = db.Column(db.Text, nullable=False)
    image_url = db.Column(db.String(512))
    order = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class Appointment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(20), nullable=False)
    appointment_date = db.Column(db.Date, nullable=False)
    appointment_time = db.Column(db.Time, nullable=False)
    message = db.Column(db.Text)
    status = db.Column(db.String(20), default="pending", nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class ContactMessage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(20))
    subject = db.Column(db.String(255), nullable=False)
    message = db.Column(db.Text, nullable=False)
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if "admin_id" not in session:
            return redirect(url_for("admin_login"))
        return fn(*args, **kwargs)
    return wrapper

@app.context_processor
def inject_globals():
    return {"current_year": datetime.now().year}

@app.route("/")
def home():
    services = Service.query.order_by(Service.order.asc(), Service.id.asc()).limit(6).all()
    return render_template("index.html", services=services)

@app.route("/services")
def services():
    return render_template("services.html", services=Service.query.order_by(Service.order.asc(), Service.id.asc()).all())

@app.route("/appointment", methods=["GET", "POST"])
def appointment():
    if request.method == "POST":
        try:
            from datetime import date, time
            appt_date = date.fromisoformat(request.form["appointment_date"])
            appt_time = time.fromisoformat(request.form["appointment_time"])
            if appt_date < date.today():
                flash("Please choose a future date.", "error")
                return redirect(url_for("appointment"))
            appt = Appointment(
                name=request.form["name"].strip(),
                email=request.form["email"].strip(),
                phone=request.form["phone"].strip(),
                appointment_date=appt_date,
                appointment_time=appt_time,
                message=request.form.get("message", "").strip(),
            )
            db.session.add(appt)
            db.session.commit()
            flash("Your appointment request has been submitted. Our team will contact you shortly.", "success")
            return redirect(url_for("appointment"))
        except (ValueError, KeyError):
            flash("Please check the date and time fields.", "error")
    return render_template("appointment.html")

@app.route("/contact", methods=["GET", "POST"])
def contact():
    if request.method == "POST":
        msg = ContactMessage(
            name=request.form["name"].strip(),
            email=request.form["email"].strip(),
            phone=request.form.get("phone", "").strip(),
            subject=request.form["subject"].strip(),
            message=request.form["message"].strip(),
        )
        db.session.add(msg)
        db.session.commit()
        flash("Your message has been sent. Thank you for contacting us.", "success")
        return redirect(url_for("contact"))
    return render_template("contact.html")

@app.route("/admin", methods=["GET", "POST"])
def admin_login():
    if "admin_id" in session:
        return redirect(url_for("admin_dashboard"))
    if request.method == "POST":
        admin = Admin.query.filter_by(username=request.form["username"].strip()).first()
        if admin and check_password_hash(admin.password_hash, request.form["password"]):
            session.clear()
            g.pop("csrf_token", None)
            generate_csrf()
            session["admin_id"] = admin.id
            session["admin_username"] = admin.username
            session.permanent = True
            return redirect(url_for("admin_dashboard"))
        flash("Invalid username or password.", "error")
    return render_template("admin_login.html")

@app.post("/admin/logout")
@admin_required
def admin_logout():
    session.clear()
    return redirect(url_for("admin_login"))

@app.route("/admin/dashboard")
@admin_required
def admin_dashboard():
    return render_template(
        "admin_dashboard.html",
        total_appointments=Appointment.query.count(),
        pending_appointments=Appointment.query.filter_by(status="pending").count(),
        new_messages=ContactMessage.query.filter_by(is_read=False).count(),
        total_services=Service.query.count(),
        appointments=Appointment.query.order_by(Appointment.created_at.desc()).limit(10).all(),
    )

@app.route("/admin/appointments")
@admin_required
def admin_appointments():
    status = request.args.get("status", "")
    query = Appointment.query.order_by(Appointment.created_at.desc())
    if status in {"pending", "approved", "rejected"}:
        query = query.filter_by(status=status)
    return render_template("admin_appointments.html", appointments=query.all(), selected_status=status)

@app.post("/admin/appointments/<int:appointment_id>/status")
@admin_required
def update_appointment_status(appointment_id):
    appointment = db.get_or_404(Appointment, appointment_id)
    new_status = request.form.get("status")
    if new_status not in {"pending", "approved", "rejected"}:
        flash("Invalid appointment status.", "error")
    else:
        appointment.status = new_status
        db.session.commit()
        flash("Appointment status updated.", "success")
    return redirect(request.referrer or url_for("admin_appointments"))

@app.route("/admin/services")
@admin_required
def admin_services():
    return render_template("admin_services.html", services=Service.query.order_by(Service.order.asc(), Service.id.asc()).all())

@app.post("/admin/services/create")
@admin_required
def create_service():
    service = Service(
        title=request.form["title"].strip(),
        short_description=request.form["short_description"].strip(),
        detailed_description=request.form["detailed_description"].strip(),
        image_url=request.form.get("image_url", "").strip(),
        order=int(request.form.get("order", 0) or 0),
    )
    db.session.add(service)
    db.session.commit()
    flash("Service created.", "success")
    return redirect(url_for("admin_services"))

@app.post("/admin/services/<int:service_id>/delete")
@admin_required
def delete_service(service_id):
    service = db.get_or_404(Service, service_id)
    db.session.delete(service)
    db.session.commit()
    flash("Service deleted.", "success")
    return redirect(url_for("admin_services"))

@app.route("/admin/messages")
@admin_required
def admin_messages():
    return render_template(
        "admin_messages.html",
        messages=ContactMessage.query.order_by(ContactMessage.created_at.desc()).all()
    )

@app.post("/admin/messages/<int:message_id>/read")
@admin_required
def mark_message_read(message_id):
    msg = db.get_or_404(ContactMessage, message_id)
    msg.is_read = not msg.is_read
    db.session.commit()
    return redirect(url_for("admin_messages"))

@app.get("/api/services")
def api_services():
    services = Service.query.order_by(Service.order.asc(), Service.id.asc()).all()
    return jsonify([
        {"id": s.id, "title": s.title, "short_description": s.short_description,
         "detailed_description": s.detailed_description, "image_url": s.image_url, "order": s.order}
        for s in services
    ])

def seed():
    db.create_all()
    configured_admin = Admin.query.filter(
        (Admin.username == admin_username) | (Admin.email == admin_email)
    ).first()
    if configured_admin and (configured_admin.username != admin_username or configured_admin.email != admin_email):
        conflict = Admin.query.filter(
            ((Admin.username == admin_username) | (Admin.email == admin_email)),
            Admin.id != configured_admin.id,
        ).first()
        if conflict:
            raise RuntimeError("Configured admin username/email conflicts with another account; resolve it before startup.")
        configured_admin.username = admin_username
        configured_admin.email = admin_email
    if not configured_admin:
        legacy_admin = Admin.query.filter_by(username="admin", email="admin@example.com").first()
        if not legacy_admin and Admin.query.count() == 1:
            legacy_admin = Admin.query.first()
        if legacy_admin:
            legacy_admin.username = admin_username
            legacy_admin.email = admin_email
            legacy_admin.password_hash = generate_password_hash(admin_password)
        else:
            db.session.add(Admin(
                username=admin_username,
                email=admin_email,
                password_hash=generate_password_hash(admin_password)
            ))
    else:
        configured_admin.password_hash = generate_password_hash(admin_password)
    if Service.query.count() == 0:
        defaults = [
            ("Assessment & Consultation", "Confidential assessment and professional guidance for individuals and families.", "A structured first step to understand needs, risks, goals and appropriate treatment options.", 1),
            ("Detoxification Support", "A supervised environment for people beginning their recovery journey.", "Individualized support and monitoring during the early stage of recovery, with referrals where specialist medical care is required.", 2),
            ("Counselling & Therapy", "One-to-one and supportive counselling focused on sustainable recovery.", "Confidential sessions designed around the individual's needs, recovery goals and family context.", 3),
            ("Family Support", "Guidance for families navigating addiction and recovery.", "Education and supportive communication strategies can help families understand recovery and build a healthier support system.", 4),
            ("Rehabilitation Program", "Structured recovery support that focuses on long-term change.", "A practical rehabilitation pathway combining routine, counselling, education and ongoing support.", 5),
            ("Aftercare & Follow-up", "Continued support after the initial treatment period.", "Follow-up planning helps individuals maintain progress and identify challenges early.", 6),
        ]
        for title, short, detailed, order in defaults:
            db.session.add(Service(title=title, short_description=short, detailed_description=detailed, order=order))
    db.session.commit()

if __name__ == "__main__":
    with app.app_context():
        seed()
    app.run(debug=os.environ.get("FLASK_DEBUG", "false").lower() == "true")
