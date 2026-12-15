import os
import secrets
import shutil
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import COOKIE_NAME, get_current_user, hash_password, sign_user_id, verify_password
from app.database import Course, Enrollment, Lesson, Payment, User, get_db, init_db

load_dotenv()
init_db()

PAYSTACK_SECRET_KEY = os.getenv("PAYSTACK_SECRET_KEY", "")
BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000")
UPLOAD_DIR = Path("uploads/videos")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
ALLOWED_VIDEO_EXTS = {".mp4", ".webm", ".mov"}

app = FastAPI(title="DarlTech Academy LMS")

def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin access required.")
    return user

class SignupPayload(BaseModel):
    full_name: str
    email: str
    password: str

class LoginPayload(BaseModel):
    email: str
    password: str

class CoursePayload(BaseModel):
    title: str
    cohort: str = "Cohort 2"
    required_fee_naira: int

@app.get("/")
def home():
    return FileResponse("app/templates/index.html")

@app.post("/auth/signup")
def signup(payload: SignupPayload, response: Response, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    if len(payload.password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters.")
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=400, detail="An account with this email already exists.")

    is_first_user = db.query(User).count() == 0
    user = User(
        full_name=payload.full_name.strip(),
        email=email,
        password_hash=hash_password(payload.password),
        role="admin" if is_first_user else "student",
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    response.set_cookie(key=COOKIE_NAME, value=sign_user_id(user.id), httponly=True, samesite="lax")
    return {"id": user.id, "full_name": user.full_name, "email": user.email, "role": user.role}

@app.post("/auth/login")
def login(payload: LoginPayload, response: Response, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    response.set_cookie(key=COOKIE_NAME, value=sign_user_id(user.id), httponly=True, samesite="lax")
    return {"id": user.id, "full_name": user.full_name, "email": user.email, "role": user.role}

@app.post("/auth/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME)
    return {"status": "logged_out"}

@app.get("/auth/me")
def me(user: User = Depends(get_current_user)):
    return {"id": user.id, "full_name": user.full_name, "email": user.email, "role": user.role}

@app.get("/courses")
def list_courses(db: Session = Depends(get_db)):
    courses = db.query(Course).order_by(Course.id.desc()).all()
    return [
        {
            "id": c.id,
            "title": c.title,
            "cohort": c.cohort,
            "required_fee_naira": c.required_fee_kobo // 100,
        }
        for c in courses
    ]

@app.post("/admin/courses")
def create_course(
    payload: CoursePayload,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if payload.required_fee_naira <= 0:
        raise HTTPException(status_code=400, detail="Fee must be greater than zero.")
    course = Course(
        title=payload.title.strip(),
        cohort=payload.cohort.strip(),
        required_fee_kobo=payload.required_fee_naira * 100,
    )
    db.add(course)
    db.commit()
    db.refresh(course)
    return {
        "id": course.id,
        "title": course.title,
        "cohort": course.cohort,
        "required_fee_naira": course.required_fee_kobo // 100,
    }

@app.post("/admin/courses/{course_id}/lessons")
def upload_lesson(
    course_id: int,
    title: str = Form(...),
    position: int = Form(1),
    video: UploadFile = File(...),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    course = db.query(Course).filter(Course.id == course_id).first()
    if not course:
        raise HTTPException(status_code=404, detail="Course not found.")

    ext = Path(video.filename or "").suffix.lower()
    if ext not in ALLOWED_VIDEO_EXTS:
        raise HTTPException(status_code=400, detail="Upload an .mp4, .webm, or .mov video file.")

    filename = f"course_{course_id}_{secrets.token_hex(8)}{ext}"
    dest = UPLOAD_DIR / filename
    with dest.open("wb") as buffer:
        shutil.copyfileobj(video.file, buffer)

    lesson = Lesson(
        course_id=course_id,
        title=title.strip(),
        video_filename=filename,
        position=position,
    )
    db.add(lesson)
    db.commit()
    db.refresh(lesson)
    return {"id": lesson.id, "course_id": course_id, "title": lesson.title, "position": lesson.position}

@app.post("/courses/{course_id}/pay")
async def start_payment(
    course_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not PAYSTACK_SECRET_KEY or PAYSTACK_SECRET_KEY.startswith("sk_test_replace"):
        raise HTTPException(status_code=500, detail="Set PAYSTACK_SECRET_KEY in .env first.")

    course = db.query(Course).filter(Course.id == course_id).first()
    if not course:
        raise HTTPException(status_code=404, detail="Course not found.")

    enrollment = (
        db.query(Enrollment)
        .filter(Enrollment.user_id == user.id, Enrollment.course_id == course.id)
        .first()
    )
    already_paid = enrollment.amount_paid_kobo if enrollment else 0
    balance_kobo = course.required_fee_kobo - already_paid
    if balance_kobo <= 0:
        return {"status": "already_paid", "message": "Course is already unlocked."}

    reference = f"dt_{course.id}_{user.id}_{secrets.token_hex(6)}"
    async with httpx.AsyncClient(timeout=20) as client:
        res = await client.post(
            "https://paystack.co",
            headers={"Authorization": f"Bearer {PAYSTACK_SECRET_KEY}"},
            json={
                "email": user.email,
                "amount": balance_kobo,
                "reference": reference,
                "callback_url": f"{BASE_URL}/payments/verify",
                "metadata": {"user_id": user.id, "course_id": course.id},
            },
        )
    data = res.json()
    if res.status_code != 200 or not data.get("status"):
        raise HTTPException(status_code=502, detail=data.get("message", "Paystack error."))

    return {
        "reference": reference,
        "amount_naira": balance_kobo // 100,
        "authorization_url": data["data"]["authorization_url"],
    }

@app.get("/payments/verify")
async def verify_payment(reference: str, db: Session = Depends(get_db)):
    if db.query(Payment).filter(Payment.reference == reference).first():
        return {"status": "already_verified"}

    async with httpx.AsyncClient(timeout=20) as client:
        res = await client.get(
            f"https://paystack.co{reference}",
            headers={"Authorization": f"Bearer {PAYSTACK_SECRET_KEY}"},
        )
    body = res.json()
    if res.status_code != 200 or not body.get("status") or body["data"]["status"] != "success":
        raise HTTPException(status_code=400, detail="Payment not verified.")

    tx = body["data"]
    user_id = int(tx["metadata"]["user_id"])
    course_id = int(tx["metadata"]["course_id"])
    amount_kobo = int(tx["amount"])

    course = db.query(Course).filter(Course.id == course_id).first()
    if not course:
        raise HTTPException(status_code=404, detail="Course not found.")

    db.add(Payment(reference=reference, user_id=user_id, course_id=course_id, amount_kobo=amount_kobo))

    enrollment = (
        db.query(Enrollment)
        .filter(Enrollment.user_id == user_id, Enrollment.course_id == course_id)
        .first()
    )
    if not enrollment:
        enrollment = Enrollment(user_id=user_id, course_id=course_id, amount_paid_kobo=0, status="pending")
        db.add(enrollment)

    enrollment.amount_paid_kobo += amount_kobo
    enrollment.status = "active" if enrollment.amount_paid_kobo >= course.required_fee_kobo else "part_paid"
    db.commit()
    return RedirectResponse(url=f"/?payment={enrollment.status}&paid={enrollment.amount_paid_kobo // 100}", status_code=303)

@app.get("/courses/{course_id}/lessons")
def list_course_lessons(
    course_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role != "admin":
        enrollment = (
            db.query(Enrollment)
            .filter(Enrollment.user_id == user.id, Enrollment.course_id == course_id)
            .first()
        )
        if not enrollment or enrollment.status != "active":
            raise HTTPException(status_code=403, detail="Complete payment to unlock this course.")

    lessons = (
        db.query(Lesson)
        .filter(Lesson.course_id == course_id)
        .order_by(Lesson.position.asc(), Lesson.id.asc())
        .all()
    )
    return [
        {
            "id": lesson.id,
            "title": lesson.title,
            "position": lesson.position,
            "stream_url": f"/courses/{course_id}/lessons/{lesson.id}/stream",
        }
        for lesson in lessons
    ]

@app.get("/courses/{course_id}/lessons/{lesson_id}/stream")
def stream_lesson(
    course_id: int,
    lesson_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role != "admin":
        enrollment = db.query(Enrollment).filter(Enrollment.user_id == user.id, Enrollment.course_id == course_id).first()
        if not enrollment or enrollment.status != "active":
            raise HTTPException(status_code=403, detail="Complete payment to watch this class.")

    lesson = db.query(Lesson).filter(Lesson.id == lesson_id, Lesson.course_id == course_id).first()
    if not lesson:
        raise HTTPException(status_code=404, detail="Lesson not found.")

    path = UPLOAD_DIR / lesson.video_filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="Video file missing on server.")

    return FileResponse(path, media_type="video/mp4")


class CreditPayload(BaseModel):
    student_email: str
    course_id: int
    amount_naira: int
    note: str = "cohort1_deposit"

class CourseTransferPayload(BaseModel):
    student_email: str
    from_course_id: int
    to_course_id: int

@app.post("/admin/enrollments/credit")
def credit_deposit(
    payload: CreditPayload,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    email = payload.student_email.strip().lower()
    student = db.query(User).filter(User.email == email).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student must sign up first.")

    course = db.query(Course).filter(Course.id == payload.course_id).first()
    if not course:
        raise HTTPException(status_code=404, detail="Course not found.")
    if payload.amount_naira <= 0:
        raise HTTPException(status_code=400, detail="Amount must be greater than zero.")

    amount_kobo = payload.amount_naira * 100
    ref = f"manual_{payload.note}_{course.id}_{student.id}_{secrets.token_hex(4)}"
    db.add(Payment(reference=ref, user_id=student.id, course_id=course.id, amount_kobo=amount_kobo))

    enrollment = (
        db.query(Enrollment)
        .filter(Enrollment.user_id == student.id, Enrollment.course_id == course.id)
        .first()
    )
    if not enrollment:
        enrollment = Enrollment(user_id=student.id, course_id=course.id, amount_paid_kobo=0, status="pending")
        db.add(enrollment)

    enrollment.amount_paid_kobo += amount_kobo
    enrollment.status = "active" if enrollment.amount_paid_kobo >= course.required_fee_kobo else "part_paid"
    db.commit()

    balance_naira = max(0, (course.required_fee_kobo - enrollment.amount_paid_kobo) // 100)
    return {
        "status": enrollment.status,
        "paid_naira": enrollment.amount_paid_kobo // 100,
        "balance_naira": balance_naira,
    }

@app.post("/admin/enrollments/transfer")
def transfer_course(
    payload: CourseTransferPayload,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if payload.from_course_id == payload.to_course_id:
        raise HTTPException(status_code=400, detail="Pick a different target course.")

    email = payload.student_email.strip().lower()
    student = db.query(User).filter(User.email == email).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student not found.")

    source = (
        db.query(Enrollment)
        .filter(Enrollment.user_id == student.id, Enrollment.course_id == payload.from_course_id)
        .first()
    )
    if not source or source.amount_paid_kobo <= 0:
        raise HTTPException(status_code=404, detail="No paid balance found on the source course.")

    target_course = db.query(Course).filter(Course.id == payload.to_course_id).first()
    if not target_course:
        raise HTTPException(status_code=404, detail="Target course not found.")

    moved_kobo = source.amount_paid_kobo
    source.amount_paid_kobo = 0
    source.status = "transferred"

    target = (
        db.query(Enrollment)
        .filter(Enrollment.user_id == student.id, Enrollment.course_id == target_course.id)
        .first()
    )
    if not target:
        target = Enrollment(user_id=student.id, course_id=target_course.id, amount_paid_kobo=0, status="pending")
        db.add(target)

    target.amount_paid_kobo += moved_kobo
    target.status = "active" if target.amount_paid_kobo >= target_course.required_fee_kobo else "part_paid"
    db.commit()

    return {
        "moved_naira": moved_kobo // 100,
        "new_status": target.status,
        "balance_naira": max(0, (target_course.required_fee_kobo - target.amount_paid_kobo) // 100),
    }


import hashlib
import hmac
import json
from fastapi import Header, Request

SCHOLARSHIP_PAYSTACK_URL = "https://paystack.shop/pay/iaw4zt9pf2"

@app.get("/scholarship/pay-link")
def scholarship_pay_link():
    return {"url": SCHOLARSHIP_PAYSTACK_URL, "amount_naira": 50000}

@app.post("/webhooks/paystack")
async def paystack_webhook(
    request: Request,
    x_paystack_signature: str = Header(default=""),
    db: Session = Depends(get_db),
):
    raw = await request.body()
    expected = hmac.new(PAYSTACK_SECRET_KEY.encode("utf-8"), raw, hashlib.sha512).hexdigest()
    if not PAYSTACK_SECRET_KEY or not hmac.compare_digest(expected, x_paystack_signature):
        raise HTTPException(status_code=401, detail="Invalid signature.")

    event = json.loads(raw.decode("utf-8"))
    if event.get("event") != "charge.success":
        return {"status": "ignored"}

    tx = event["data"]
    reference = tx["reference"]
    if db.query(Payment).filter(Payment.reference == reference).first():
        return {"status": "already_recorded"}

    email = tx["customer"]["email"].strip().lower()
    student = db.query(User).filter(User.email == email).first()
    if not student:
        return {"status": "no_matching_user"}

    meta = tx.get("metadata") or {}
    course_id = meta.get("course_id")
    course = (
        db.query(Course).filter(Course.id == int(course_id)).first()
        if course_id
        else db.query(Course).order_by(Course.id.asc()).first()
    )
    if not course:
        return {"status": "no_course_found"}

    amount_kobo = int(tx["amount"])
    db.add(Payment(reference=reference, user_id=student.id, course_id=course.id, amount_kobo=amount_kobo))

    enrollment = (
        db.query(Enrollment)
        .filter(Enrollment.user_id == student.id, Enrollment.course_id == course.id)
        .first()
    )
    if not enrollment:
        enrollment = Enrollment(user_id=student.id, course_id=course.id, amount_paid_kobo=0, status="pending")
        db.add(enrollment)

    enrollment.amount_paid_kobo += amount_kobo
    enrollment.status = "active" if enrollment.amount_paid_kobo >= course.required_fee_kobo else "part_paid"
    db.commit()
    return {"status": enrollment.status}
