from fastapi import FastAPI, HTTPException, Depends, BackgroundTasks
from pydantic import BaseModel, Field
from fastapi.responses import StreamingResponse, HTMLResponse
from typing import List, Optional
from datetime import datetime
import sqlite3
import random
import io
import logging
from fpdf import FPDF
from contextlib import contextmanager
from fastapi.security.api_key import APIKeyHeader
from starlette.status import HTTP_403_FORBIDDEN

# --- CONFIGURATION ---
app = FastAPI(title="ENERGIX GABON ⚡", version="3.0")
DB_NAME = "energix_gabon_v3.db"
API_KEY_NAME = "X-Energix-Token"
SECRET_TOKEN = "GABON-241-PRO-99"
api_key_header = APIKeyHeader(name=API_KEY_NAME, auto_error=False)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ENERGIX")

# --- BASE DE DONNÉES ---
@contextmanager
def get_db():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    try: yield conn
    finally: conn.close()

def init_db():
    with get_db() as conn:
        c = conn.cursor()
        c.execute("""CREATE TABLE IF NOT EXISTS reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, zone TEXT, type TEXT,
            description TEXT, status TEXT DEFAULT 'En attente', priority INTEGER DEFAULT 0,
            latitude REAL, longitude REAL, photo_url TEXT, votes INTEGER DEFAULT 0, created_at TEXT)""")
        c.execute("""CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, phone TEXT UNIQUE, 
            neighborhood TEXT, is_premium INTEGER DEFAULT 0)""")
        c.execute("CREATE TABLE IF NOT EXISTS outages (id INTEGER PRIMARY KEY AUTOINCREMENT, zone TEXT, start_time TEXT, end_time TEXT, reason TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS products (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, price REAL, stock INTEGER, category TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS transactions (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, type TEXT, amount REAL, reference TEXT, status TEXT DEFAULT 'Succès')")
        conn.commit()

def seed_products():
    with get_db() as conn:
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM products")
        if c.fetchone()[0] == 0:
            products = [
                ("Kit Solaire Akanda", 85000, 50, "Kits"),
                ("Lampe Ogooué", 12500, 150, "Eclairage"),
                ("Powerbank 20Ah", 18000, 100, "Energie")
            ]
            c.executemany("INSERT INTO products (name, price, stock, category) VALUES (?,?,?,?)", products)
            conn.commit()

init_db()
seed_products()

# --- MODÈLES ---
class ReportCreate(BaseModel):
    user_id: int
    zone: str
    type: str
    description: Optional[str] = None
    latitude: float = Field(..., json_schema_extra={"example": 0.3901})
    longitude: float = Field(..., json_schema_extra={"example": 9.4544})
    photo_url: Optional[str] = None

class UserCreate(BaseModel):
    name: str
    phone: str
    neighborhood: str

# --- FONCTIONS DE SÉCURITÉ ---
async def verify_admin(api_key: str = Depends(api_key_header)):
    if api_key != SECRET_TOKEN: raise HTTPException(status_code=403, detail="Accès refusé")
    return api_key

def send_sms(phone: str, message: str):
    logger.info(f"📲 [SMS] {phone} : {message}")

# --- ROUTES UTILISATEURS & PAGES ---
@app.get("/", response_class=HTMLResponse)
def home():
    return """
    <body style='font-family:sans-serif; text-align:center; padding:50px; background:#f8fafc;'>
        <h1 style='color:#1e40af;'>ENERGIX GABON ⚡🇬🇦</h1>
        <p>Le système expert de gestion énergétique est prêt.</p>
        <a href='/docs' style='background:#1e40af; color:white; padding:12px 25px; text-decoration:none; border-radius:8px; font-weight:bold;'>Ouvrir le Panneau de Contrôle</a>
    </body>
    """

@app.post("/users", tags=["Utilisateurs"])
def register_user(user: UserCreate, bg_tasks: BackgroundTasks):
    try:
        with get_db() as conn:
            c = conn.cursor()
            c.execute("INSERT INTO users (name, phone, neighborhood) VALUES (?,?,?)", (user.name, user.phone, user.neighborhood))
            conn.commit()
            bg_tasks.add_task(send_sms, user.phone, f"Bienvenue {user.name} sur ENERGIX GABON ⚡. Votre compte est actif.")
            return {"id": c.lastrowid, "status": "Inscrit avec succès"}
    except sqlite3.IntegrityError: raise HTTPException(status_code=400, detail="Téléphone déjà utilisé")

# --- ROUTES ADMINISTRATION (REVENUS & STOCK) ---
@app.get("/admin/revenue", tags=["Administration"], dependencies=[Depends(verify_admin)])
def get_total_revenue():
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT SUM(amount) FROM transactions WHERE type = 'EDEN'")
        rev_eden = cursor.fetchone()[0] or 0
        cursor.execute("SELECT SUM(amount) FROM transactions WHERE type = 'PRODUCT'")
        rev_shop = cursor.fetchone()[0] or 0
        cursor.execute("SELECT COUNT(*) FROM transactions")
        total_sales = cursor.fetchone()[0] or 0

    return {
        "date_rapport": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "chiffre_affaires_eden": f"{rev_eden:,} FCFA",
        "chiffre_affaires_boutique": f"{rev_shop:,} FCFA",
        "total_global": f"{(rev_eden + rev_shop):,} FCFA",
        "transactions": total_sales
    }

@app.get("/admin/alerts/stock", tags=["Administration"], dependencies=[Depends(verify_admin)])
def check_low_stock():
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT name, stock, category FROM products WHERE stock < 5")
        low_stock_items = cursor.fetchall()

    if not low_stock_items:
        return {"message": "✅ Stocks OK.", "statut": "Sain"}

    alerts = [{"produit": i[0], "stock": i[1], "alerte": "REAPPRO"} for i in low_stock_items]
    return {"statut": "CRITIQUE", "nb_alertes": len(alerts), "details": alerts}

# --- LANCEMENT (TOUJOURS À LA FIN) ---
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
