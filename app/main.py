from fastapi import FastAPI

app = FastAPI(title="DarlTech Academy LMS")


@app.get("/")
def home():
    return {"status": "ok", "message": "DarlTech Academy LMS is running"}
