
import os
import json
import zipfile
import threading
from datetime import datetime, timedelta
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Depends
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import create_engine, Column, Integer, String, Text, DateTime
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from openai import OpenAI
import requests
import uvicorn

# ===================== 配置 =====================
load_dotenv()
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
os.makedirs(DATA_DIR, exist_ok=True)

# 数据库
SQLALCHEMY_DATABASE_URL = f"sqlite:///{os.path.join(DATA_DIR, 'agent.db')}"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# MiMO模型
client = OpenAI(
    api_key=os.getenv("MIMO_API_KEY", ""),
    base_url=os.getenv("MIMO_BASE_URL", "https://api.xiaomimimo.com/v1")
)
MIMO_MODEL = os.getenv("MIMO_MODEL", "MiMO-Mini")

# 调度器
scheduler = BackgroundScheduler(timezone="Asia/Shanghai")

# ===================== 数据库模型 =====================
class OperationTask(Base):
    __tablename__ = "tasks"
    id = Column(Integer, primary_key=True)
    task_name = Column(String(200))
    task_type = Column(String(50))
    task_status = Column(String(20), default="pending")
    cron_expression = Column(String(100))
    target_platform = Column(String(200))
    task_config = Column(Text)
    created_at = Column(DateTime, default=datetime.now)
    last_run_time = Column(DateTime)
    next_run_time = Column(DateTime)

class TaskLog(Base):
    __tablename__ = "logs"
    id = Column(Integer, primary_key=True)
    task_id = Column(Integer)
    agent_name = Column(String(50))
    log_level = Column(String(20))
    content = Column(Text)
    created_at = Column(DateTime, default=datetime.now)

class TaskReport(Base):
    __tablename__ = "reports"
    id = Column(Integer, primary_key=True)
    task_id = Column(Integer)
    report_title = Column(String(200))
    report_content = Column(Text)
    created_at = Column(DateTime, default=datetime.now)

Base.metadata.create_all(bind=engine)

def get_db():
    db = SessionLocal()
    try: yield db
    finally: db.close()

# ===================== Agent核心 =====================
class BaseAgent:
    def __init__(self, name, task_id, db):
        self.name = name
        self.task_id = task_id
        self.db = db

    def call_llm(self, prompt, temp=0.7):
        resp = client.chat.completions.create(model=MIMO_MODEL, messages=[{"role":"user","content":prompt}], temperature=temp)
        return resp.choices[0].message.content

    def log(self, level, msg):
        log = TaskLog(task_id=self.task_id, agent_name=self.name, log_level=level, content=msg)
        self.db.add(log)
        self.db.commit()

class MonitorAgent(BaseAgent):
    def run(self, data):
        self.log("info", "监测Agent执行")
        prompt = f"监测平台{data.get('platform')}，关键词{data.get('keywords')}，返回JSON数据"
        return self.call_llm(prompt, 0.3)

class AnalysisAgent(BaseAgent):
    def run(self, data):
        self.log("info", "分析Agent执行")
        prompt = f"分析数据：{data}，返回JSON分析报告"
        return self.call_llm(prompt, 0.4)

class DecisionAgent(BaseAgent):
    def run(self, data):
        self.log("info", "决策Agent执行")
        prompt = f"根据分析生成执行策略：{data}，返回JSON决策清单"
        return self.call_llm(prompt, 0.5)

class ExecuteAgent(BaseAgent):
    def run(self, data):
        self.log("info", "执行Agent执行")
        prompt = f"执行决策：{data}，返回执行结果"
        return self.call_llm(prompt, 0.6)

class ReviewAgent(BaseAgent):
    def run(self, data):
        self.log("info", "复盘Agent执行")
        prompt = f"全链路复盘：{data}，生成专业报告"
        return self.call_llm(prompt, 0.4)

# ===================== 任务执行 =====================
def run_task(task_id):
    db = SessionLocal()
    task = db.query(OperationTask).filter(OperationTask.id == task_id).first()
    if not task: return

    task.task_status = "running"
    task.last_run_time = datetime.now()
    db.commit()

    config = json.loads(task.task_config or "{}")
    data = {"platform": task.target_platform, "keywords": config.get("keywords", [])}

    # 全链路Agent执行
    monitor = MonitorAgent("监测", task_id, db).run(data)
    analysis = AnalysisAgent("分析", task_id, db).run(monitor)
    decision = DecisionAgent("决策", task_id, db).run(analysis)
    execute = ExecuteAgent("执行", task_id, db).run(decision)
    review = ReviewAgent("复盘", task_id, db).run({"monitor":monitor,"analysis":analysis,"decision":decision,"execute":execute})

    # 保存报告
    report = TaskReport(task_id=task_id, report_title=f"{task.task_name}-复盘报告", report_content=review)
    db.add(report)
    task.task_status = "finished"
    db.commit()
    db.close()

# ===================== API接口 =====================
app = FastAPI(title="MiMO Agent System")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"])

# 静态文件
app.mount("/", StaticFiles(directory="web", html=True), name="web")

# 下载代码包
@app.get("/api/download/project")
def download():
    zip_path = os.path.join(DATA_DIR, "project.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, _, files in os.walk(BASE_DIR):
            for f in files:
                if f.endswith((".py",".md",".txt",".html",".example")) and "data" not in root:
                    zf.write(os.path.join(root,f), os.path.relpath(os.path.join(root,f), BASE_DIR))
    return FileResponse(zip_path, filename="MiMO-Agent-Project.zip")

# 任务接口
@app.get("/api/task/list")
def task_list(db=Depends(get_db)):
    return {"data": db.query(OperationTask).all()}

@app.post("/api/task/create")
def create_task(data: dict, db=Depends(get_db)):
    task = OperationTask(
        task_name=data["name"],
        task_type=data["type"],
        target_platform=data.get("platform"),
        cron_expression=data.get("cron"),
        task_config=json.dumps(data.get("config", {}))
    )
    db.add(task)
    db.commit()
    return {"id": task.id}

@app.post("/api/task/run/{task_id}")
def run_now(task_id: int):
    threading.Thread(target=run_task, args=(task_id,)).start()
    return {"msg": "执行中"}

@app.get("/api/task/logs/{task_id}")
def get_logs(task_id: int, db=Depends(get_db)):
    return {"data": db.query(TaskLog).filter(TaskLog.task_id == task_id).all()}

@app.get("/api/task/reports/{task_id}")
def get_reports(task_id: int, db=Depends(get_db)):
    return {"data": db.query(TaskReport).filter(TaskReport.task_id == task_id).all()}

# ===================== 启动 =====================
@app.on_event("startup")
def start():
    scheduler.start()
    print("✅ 系统启动成功：http://127.0.0.1:8000")

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)