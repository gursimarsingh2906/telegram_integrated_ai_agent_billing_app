from flask import Flask, render_template, request, jsonify, redirect
import sqlite3
from database import init_db
from ai_agent import chat_with_ai

app = Flask(__name__)
init_db()

# ===============================
# 🏠 Home Page
# ===============================
@app.route("/")
def index():
    conn = sqlite3.connect("billing.db")
    c = conn.cursor()
    c.execute("SELECT * FROM products")
    products = c.fetchall()
    c.execute("SELECT * FROM orders")
    orders = c.fetchall()
    conn.close()
    return render_template("index.html", products=products, orders=orders)

# ===============================
# ➕ Add Product
# ===============================
@app.route("/add_product", methods=["POST"])
def add_product():
    name = request.form["name"]
    stock = request.form["stock"]
    threshold = request.form["threshold"]
    
    conn = sqlite3.connect("billing.db")
    c = conn.cursor()
    c.execute(
        "INSERT INTO products(name, stock, threshold) VALUES (?, ?, ?)",
        (name, stock, threshold)
    )
    conn.commit()
    conn.close()
    return redirect("/")

# ===============================
# ➕ Add Supplier
# ===============================
@app.route("/add_supplier", methods=["POST"])
def add_supplier():
    product = request.form["product"]
    supplier = request.form["supplier"]
    price = request.form["price"]
    
    conn = sqlite3.connect("billing.db")
    c = conn.cursor()
    c.execute("""
        INSERT INTO suppliers(product_name, supplier_name, price_per_unit)
        VALUES (?, ?, ?)
    """, (product, supplier, price))
    conn.commit()
    conn.close()
    return redirect("/")

# ===============================
# 💬 Chat API
# ===============================
@app.route("/chat", methods=["POST"])
def chat():
    try:
        message = request.json.get("message")
        if not message:
            return jsonify({"error": "No message provided"}), 400
        
        reply = chat_with_ai(message)
        return jsonify({"reply": reply})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# ===============================
# 🤖 Autonomous Inventory Trigger
# ===============================
@app.route("/auto_inventory")
def auto_inventory():
    try:
        reply = chat_with_ai("Check inventory and reorder low stock items")
        return jsonify({"reply": reply})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == "__main__":
    app.run(debug=True)