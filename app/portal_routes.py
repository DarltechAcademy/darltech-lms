import json
import secrets

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import Course, Lesson, User, get_db
from app.portal_models import (
    Assignment,
    AssignmentSubmission,
    Certificate,
    CommunityPost,
    LessonCompletion,
    Message,
    ProjectSubmission,
    Quiz,
    QuizAttempt,
    UserPreference,
    init_portal_tables,
)

init_portal_tables()
router = APIRouter(prefix="/portal", tags=["portal"])


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin access required.")
    return user


class ToggleLessonIn(BaseModel):
    course_id: int
    lesson_id: int


class PostIn(BaseModel):
    title: str
    body: str


class AssignmentIn(BaseModel):
    course_id: int
    title: str
    instructions: str
    due_date: str = "TBD"


class SubmitAssignmentIn(BaseModel):
    submission_url: str


class QuizIn(BaseModel):
    course_id: int
    question: str
    options: list[str]
    correct_index: int


class QuizAnswerIn(BaseModel):
    selected_index: int


class ProjectIn(BaseModel):
    course_id: int
    title: str
    repo_url: str


class MessageIn(BaseModel):
    recipient_email: str | None = None
    subject: str
    body: str


class ProfileIn(BaseModel):
    full_name: str


class SettingsIn(BaseModel):
    playback_speed: str = "1.0"
    email_alerts: bool = True


@router.get("/summary")
def summary(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    done_rows = db.query(LessonCompletion).filter(LessonCompletion.user_id == user.id).all()
    done_keys = [f"{r.course_id}:{r.lesson_id}" for r in done_rows]
    total_lessons = db.query(Lesson).count()
    total_assignments = db.query(Assignment).count()
    done_assignments = (
        db.query(AssignmentSubmission).filter(AssignmentSubmission.user_id == user.id).count()
    )
    total_projects = db.query(ProjectSubmission).filter(ProjectSubmission.user_id == user.id).count()
    total_certs = db.query(Certificate).filter(Certificate.user_id == user.id).count()
    unread = (
        db.query(Message)
        .filter(
            (Message.recipient_id == user.id) | (Message.recipient_id.is_(None)),
            Message.is_read.is_(False),
        )
        .count()
    )
    return {
        "done_keys": done_keys,
        "done_lessons": len(done_keys),
        "total_lessons": total_lessons,
        "done_assignments": done_assignments,
        "total_assignments": total_assignments,
        "projects_count": total_projects,
        "certs_count": total_certs,
        "unread_messages": unread,
    }


@router.post("/lessons/toggle")
def toggle_lesson(
    payload: ToggleLessonIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    existing = (
        db.query(LessonCompletion)
        .filter(
            LessonCompletion.user_id == user.id,
            LessonCompletion.lesson_id == payload.lesson_id,
        )
        .first()
    )
    if existing:
        db.delete(existing)
        db.commit()
        return {"completed": False}
    db.add(
        LessonCompletion(
            user_id=user.id,
            course_id=payload.course_id,
            lesson_id=payload.lesson_id,
        )
    )
    db.commit()
    return {"completed": True}


@router.get("/community")
def list_posts(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(CommunityPost).order_by(CommunityPost.id.desc()).limit(30).all()
    return [
        {
            "id": r.id,
            "author_name": r.author_name,
            "title": r.title,
            "body": r.body,
            "created_at": r.created_at.strftime("%b %d, %H:%M") if r.created_at else "",
        }
        for r in rows
    ]


@router.post("/community")
def create_post(
    payload: PostIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    post = CommunityPost(
        user_id=user.id,
        author_name=user.full_name,
        title=payload.title.strip(),
        body=payload.body.strip(),
    )
    db.add(post)
    db.commit()
    return {"id": post.id}


@router.get("/assignments")
def list_assignments(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    subs = {
        s.assignment_id: s
        for s in db.query(AssignmentSubmission).filter(AssignmentSubmission.user_id == user.id).all()
    }
    rows = db.query(Assignment).order_by(Assignment.id.desc()).all()
    return [
        {
            "id": a.id,
            "course_id": a.course_id,
            "title": a.title,
            "instructions": a.instructions,
            "due_date": a.due_date,
            "submitted_url": subs[a.id].submission_url if a.id in subs else None,
        }
        for a in rows
    ]


@router.post("/assignments/{assignment_id}/submit")
def submit_assignment(
    assignment_id: int,
    payload: SubmitAssignmentIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sub = (
        db.query(AssignmentSubmission)
        .filter(
            AssignmentSubmission.assignment_id == assignment_id,
            AssignmentSubmission.user_id == user.id,
        )
        .first()
    )
    if sub:
        sub.submission_url = payload.submission_url.strip()
    else:
        db.add(
            AssignmentSubmission(
                assignment_id=assignment_id,
                user_id=user.id,
                submission_url=payload.submission_url.strip(),
            )
        )
    db.commit()
    return {"status": "submitted"}


@router.post("/admin/assignments")
def admin_create_assignment(
    payload: AssignmentIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    row = Assignment(**payload.model_dump())
    db.add(row)
    db.commit()
    return {"id": row.id}


@router.get("/quizzes")
def list_quizzes(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    attempts = {
        a.quiz_id: a
        for a in db.query(QuizAttempt).filter(QuizAttempt.user_id == user.id).all()
    }
    rows = db.query(Quiz).order_by(Quiz.id.asc()).all()
    return [
        {
            "id": q.id,
            "course_id": q.course_id,
            "question": q.question,
            "options": json.loads(q.options_json),
            "answered": q.id in attempts,
            "is_correct": attempts[q.id].is_correct if q.id in attempts else None,
        }
        for q in rows
    ]


@router.post("/quizzes/{quiz_id}/answer")
def answer_quiz(
    quiz_id: int,
    payload: QuizAnswerIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    quiz = db.query(Quiz).filter(Quiz.id == quiz_id).first()
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found.")
    correct = payload.selected_index == quiz.correct_index
    attempt = (
        db.query(QuizAttempt)
        .filter(QuizAttempt.quiz_id == quiz_id, QuizAttempt.user_id == user.id)
        .first()
    )
    if attempt:
        attempt.selected_index = payload.selected_index
        attempt.is_correct = correct
    else:
        db.add(
            QuizAttempt(
                quiz_id=quiz_id,
                user_id=user.id,
                selected_index=payload.selected_index,
                is_correct=correct,
            )
        )
    db.commit()
    return {"is_correct": correct}


@router.post("/admin/quizzes")
def admin_create_quiz(
    payload: QuizIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    row = Quiz(
        course_id=payload.course_id,
        question=payload.question.strip(),
        options_json=json.dumps(payload.options),
        correct_index=payload.correct_index,
    )
    db.add(row)
    db.commit()
    return {"id": row.id}


@router.get("/projects")
def list_projects(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(ProjectSubmission)
        .filter(ProjectSubmission.user_id == user.id)
        .order_by(ProjectSubmission.id.desc())
        .all()
    )
    return [
        {
            "id": p.id,
            "course_id": p.course_id,
            "title": p.title,
            "repo_url": p.repo_url,
            "status": p.status,
        }
        for p in rows
    ]


@router.post("/projects")
def submit_project(
    payload: ProjectIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = ProjectSubmission(
        user_id=user.id,
        course_id=payload.course_id,
        title=payload.title.strip(),
        repo_url=payload.repo_url.strip(),
    )
    db.add(row)
    db.commit()
    return {"id": row.id}


@router.get("/certificates")
def list_certificates(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(Certificate).filter(Certificate.user_id == user.id).all()
    courses = {c.id: c.title for c in db.query(Course).all()}
    return [
        {
            "code": c.code,
            "course_title": courses.get(c.course_id, f"Course #{c.course_id}"),
            "issued_at": c.issued_at.strftime("%b %d, %Y") if c.issued_at else "",
        }
        for c in rows
    ]


@router.post("/admin/certificates/{user_id}/{course_id}")
def issue_certificate(
    user_id: int,
    course_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    existing = (
        db.query(Certificate)
        .filter(Certificate.user_id == user_id, Certificate.course_id == course_id)
        .first()
    )
    if existing:
        return {"code": existing.code}
    code = f"DTA-{secrets.token_hex(4).upper()}"
    db.add(Certificate(user_id=user_id, course_id=course_id, code=code))
    db.commit()

@router.get("/admin/students")
def admin_list_students(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    from app.database import Enrollment

    users = db.query(User).order_by(User.id.asc()).all()
    enrollments = db.query(Enrollment).all()
    paid_by_user: dict[int, int] = {}
    statuses_by_user: dict[int, list[str]] = {}
    for enr in enrollments:
        paid_by_user[enr.user_id] = paid_by_user.get(enr.user_id, 0) + enr.amount_paid_kobo
        statuses_by_user.setdefault(enr.user_id, []).append(f"#{enr.course_id}:{enr.status}")

    return [
        {
            "id": u.id,
            "full_name": u.full_name,
            "email": u.email,
            "role": u.role,
            "paid_naira": paid_by_user.get(u.id, 0) // 100,
            "enrollments": ", ".join(statuses_by_user.get(u.id, [])) or "none",
        }
        for u in users
    ]

