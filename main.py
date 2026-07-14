from fastapi import FastAPI

from app.routers.auth import router as auth_router
from app.routers.deployments import router as deployments_router

app = FastAPI()
app.include_router(auth_router)
app.include_router(deployments_router)


@app.get("/")
def home():
    return {"message": "DockDeploy backend is running!"}
