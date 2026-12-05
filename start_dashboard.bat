@echo off
cd /d C:\avi-major-project
call venv\Scripts\activate.bat
start "" streamlit run dashboard/app.py --server.port 8501 --server.headless true
echo Dashboard starting... Open http://localhost:8501 in your browser
