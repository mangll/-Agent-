# MiMO 多Agent 全链路运营自动化系统
基于小米MiMO大模型的5 Agent长链推理自动化运营平台，支持舆情监测、数据分析、智能决策、自动执行、复盘迭代全闭环。

## 核心功能
- 🤖 5大Agent协同：监测/分析/决策/执行/复盘
- 📊 可视化Web控制台
- 📥 一键下载完整项目代码
- ⏰ 定时任务调度
- 📝 自动生成运营复盘报告

## 快速启动
1. 安装依赖：pip install -r requirements.txt
2. 复制.env.example为.env，填入MiMO API Key
3. 启动：python main.py
4. 访问：http://127.0.0.1:8000

## 技术栈
- 大模型：小米MiMO
- 后端：FastAPI
- 数据库：SQLite
- 前端：Vue3 + Element Plus
- 调度：APScheduler