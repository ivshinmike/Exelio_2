"""
Точка входа для miniCRM (MVP).

Запуск API (PowerShell):
    $env:CRM_DB_PATH = "D:\\Exelio_2\\minicrm.sqlite3"
    .\\venv\\Scripts\\python.exe -m uvicorn backend.crm_api:app --reload

Запуск GUI (Tkinter клиент, ходит в API по HTTP):
    $env:CRM_API_BASE_URL = "http://127.0.0.1:8000"
    .\\venv\\Scripts\\python.exe .\\gui\\tk_client.py
"""
