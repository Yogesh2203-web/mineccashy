from flask import Flask, request, jsonify
import sqlite3

app = Flask(__name__)

import hashlib
import hmac
import time

BOT_TOKEN = "YOUR_BOT_TOKEN"


@app.route("/telegram-login", methods=["POST"])
def telegram_login():

    data = request.json

    check_hash = data.pop("hash")

    # create data check string
    data_check = "\n".join([f"{k}={v}" for k,v in sorted(data.items())])

    secret_key = hashlib.sha256(BOT_TOKEN.encode()).digest()

    hmac_hash = hmac.new(secret_key, data_check.encode(), hashlib.sha256).hexdigest()

    # verify
    if hmac_hash != check_hash:
        return jsonify({"status": "invalid"})

    # check time (optional)
    if time.time() - int(data["auth_date"]) > 86400:
        return jsonify({"status": "expired"})

    telegram_id = str(data["id"])

    conn = sqlite3.connect("referral.db")
    c = conn.cursor()

    # create user if not exists
    c.execute("SELECT * FROM users WHERE telegram=?", (telegram_id,))
    if not c.fetchone():
        ref_code = "USER" + telegram_id[-4:]

        c.execute("""
        INSERT INTO users (telegram, ref_code)
        VALUES (?, ?)
        """, (telegram_id, ref_code))

    conn.commit()
    conn.close()

    return jsonify({"status": "success"})
# =========================
# 🔥 DATABASE
# =========================

def init_db():
    conn = sqlite3.connect("referral.db")
    c = conn.cursor()

    c.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        telegram TEXT UNIQUE,
        ref_code TEXT,
        referred_by TEXT,
        deposit REAL DEFAULT 0,
        wallet REAL DEFAULT 0,
        reward_given INTEGER DEFAULT 0
    )
    """)

    conn.commit()
    conn.close()

init_db()


# =========================
# 🔥 REGISTER USER
# =========================

@app.route("/register", methods=["POST"])
def register():

    data = request.json
    telegram = data["telegram"]
    ref = data.get("ref")

    ref_code = "USER" + telegram[-4:]

    conn = sqlite3.connect("referral.db")
    c = conn.cursor()

    try:
        c.execute("""
        INSERT INTO users (telegram, ref_code, referred_by)
        VALUES (?, ?, ?)
        """, (telegram, ref_code, ref))
    except:
        return jsonify({"status": "exists"})

    conn.commit()
    conn.close()

    return jsonify({"status": "success", "ref_code": ref_code})


# =========================
# 🔥 DEPOSIT (IMPORTANT)
# =========================
import razorpay
import hmac
import hashlib

# 🔐 YOUR KEYS
RAZORPAY_KEY_ID = "YOUR_KEY_ID"
RAZORPAY_SECRET = "YOUR_KEY_SECRET"

client = razorpay.Client(auth=(RAZORPAY_KEY_ID, RAZORPAY_SECRET))


# =========================
# 🔥 SECURE DEPOSIT
# =========================
@app.route("/deposit", methods=["POST"])
def deposit():

    data = request.json

    telegram = data.get("telegram")
    amount = data.get("amount")
    payment_id = data.get("payment_id")

    # ❌ BASIC VALIDATION
    if not telegram or not amount or not payment_id:
        return jsonify({"status": "error", "msg": "Invalid data"})

    try:
        # 🔥 FETCH PAYMENT FROM RAZORPAY
        payment = client.payment.fetch(payment_id)

        # ❌ CHECK STATUS
        if payment["status"] != "captured":
            return jsonify({"status": "failed", "msg": "Payment not captured"})

        # ❌ CHECK AMOUNT MATCH (IMPORTANT)
        paid_amount = payment["amount"] / 100  # convert paisa → ₹

        if float(paid_amount) != float(amount):
            return jsonify({"status": "failed", "msg": "Amount mismatch"})

    except Exception as e:
        return jsonify({"status": "error", "msg": str(e)})

    conn = sqlite3.connect("referral.db")
    c = conn.cursor()

    # ❌ PREVENT DOUBLE PAYMENT (IMPORTANT)
    c.execute("SELECT * FROM transactions WHERE payment_id=?", (payment_id,))
    if c.fetchone():
        conn.close()
        return jsonify({"status": "duplicate"})

    # 🔥 SAVE TRANSACTION
    c.execute("""
    INSERT INTO transactions (telegram, amount, payment_id)
    VALUES (?, ?, ?)
    """, (telegram, amount, payment_id))

    # 🔥 UPDATE USER DEPOSIT
    c.execute("""
    UPDATE users SET deposit = deposit + ?
    WHERE telegram=?
    """, (amount, telegram))

    # 🔥 GET USER
    c.execute("SELECT referred_by, reward_given FROM users WHERE telegram=?", (telegram,))
    user = c.fetchone()

    if user:
        referred_by, reward_given = user

        # 🔥 REFERRAL REWARD (ONLY ONCE)
        if amount >= 500 and referred_by and reward_given == 0:

            # give ₹25 to user
            c.execute("""
            UPDATE users SET wallet = wallet + 25, reward_given=1
            WHERE telegram=?
            """, (telegram,))

            # give ₹50 to referrer
            c.execute("""
            UPDATE users SET wallet = wallet + 50
            WHERE ref_code=?
            """, (referred_by,))

    conn.commit()
    conn.close()

    return jsonify({"status": "success"})


# =========================
# 🔥 GET USER
# =========================

@app.route("/user/<telegram>")
def get_user(telegram):

    conn = sqlite3.connect("referral.db")
    c = conn.cursor()

    c.execute("""
    SELECT wallet, ref_code FROM users WHERE telegram=?
    """, (telegram,))

    user = c.fetchone()

    conn.close()

    if not user:
        return jsonify({"error": "not found"})

    return jsonify({
        "wallet": user[0],
        "ref_code": user[1]
    })


if __name__ == "__main__":
    app.run(debug=True)