# app/main.py

import os
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

ENV_PATH = os.path.join(os.path.dirname(__file__), ".env")
if os.path.exists(ENV_PATH):
    load_dotenv(ENV_PATH)

app = FastAPI(
    title="Noos & BV Backend",
    root_path="/Noos_BV",
)

# app.add_middleware(
#     CORSMiddleware,
#     allow_origins=[
#         "http://localhost:5173",
#         "https://localhost:5173",
#         "https://tanishqdigitalmerch.titan.in",
#         "https://uat-tanishqdigitalmerch.titan.in",
#         "https://tanishqmerchtools.titan.in/",
#         "https://digital.titan.in",
#     ],
#     allow_credentials=True,
#     allow_methods=["*"],
#     allow_headers=["*"],
# )

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "https://localhost:5173",
        "https://tanishqdigitalmerch.titan.in",
        "https://uat-tanishqdigitalmerch.titan.in",
        "https://tanishqmerchtools.titan.in",  
        "https://digital.titan.in",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# -----------------------------
# Routers
# -----------------------------
from app.API.base_data import router as base_data_router
from app.API.LogicOneAPIList import router as logic1_base_router   
from app.API.LogicTwoAPIList import router as logic2_base_router

app.include_router(base_data_router)
app.include_router(logic1_base_router)   
app.include_router(logic2_base_router)

# -----------------------------
# Health check
# -----------------------------
@app.get("/health")
def health_check():
    return {"status": "ok"}
