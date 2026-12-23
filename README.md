# GramSaathi — Voice-Based Micro-Finance Buddy for Rural Workers

**Theme:** Financial Inclusion + AI Accessibility  
**Impact:** Aligns with **UN SDG 1 (No Poverty)** and **Digital India** by turning irregular daily wages (₹200–₹500/day) into micro-savings habits and formal government loan eligibility via voice in **Hindi, Tamil, Telugu, and English**.

## Quick Start

Double-click `start.bat`, or run:

```bash
cd "D:\My projects\Rural_Finance_buddy"
python app.py
```

Open **http://127.0.0.1:8080** in Chrome/Edge (recommended for live Web Speech API microphone + voice output).

> **Note:** Works 100% offline with built-in SQLite storage, multilingual NLP parser, custom Canvas charts, and one-tap voice demo chips for noisy hackathon rooms.

## All 11 Features Included

1. **Voice-Based Income Recording** — Web Speech API (`hi-IN`, `ta-IN`, `te-IN`, `en-IN`) + multilingual NLP parser for digits, Indic scripts (`५००`), and spoken words (`paanch sau`, `ainooru`, `aidu vandalu`).
2. **Automatic Micro-Investment Engine** — Adjustable 1%–3% (default **1.6% Smart**: `₹500 → ₹8` auto-invest, `₹492` remaining) allocated across Emergency Buffer, Post Office RD, and Digital Gold.
3. **Savings Wallet Dashboard** — Total Safe Savings, Today's Auto-Invest, Monthly Summary, Days Saved & Streak, plus editable transaction ledger.
4. **Government Loan Eligibility Checker** — Real-time eligibility for **PM Jan Dhan Yojana**, **PM Mudra Shishu (₹50,000)**, **PM SVANidhi**, and **PM Mudra Kishore**, with document checklists and voice readout.
5. **Financial Health Score (0–100)** — Animated gauge weighted across consistency (30), regularity (25), discipline (25), and savings rate (20), with voice readout.
6. **Income Stability Tracker** — Interactive **7-day / 30-day** Canvas bar chart with average line, stability score, best day, and missed days.
7. **Moneylender vs Govt Loan Comparison** — Live sliders comparing **36%–60% local moneylenders** vs **~8% PM Mudra** (default ₹10,000 @ 48% vs 8% → **₹4,000 extra saved**).
8. **Voice Reminder System** — Detects 2+ days of inactivity and triggers `"Aapne 2 din se income record nahi kiya."` (includes **Test 2-Day Gap** demo button).
9. **Savings Goal Mode** — Create goals via form or voice (`"Cycle kharidni hai"`, `"Beti ki padhai"`) with days-needed countdown and 90-day daily plan.
10. **Family & SHG Group Mode** — Track Husband, Wife, and SHG members with combined savings pool, share %, credit power, and instant member switching.
11. **Emergency Fund Alert Mode** — Triggered via SOS button or voice (`"Paise ki zarurat hai"`), highlights `< ₹100` critical warning, recommends safe govt credit, and calculates EMI + moneylender savings.

## 60-Second Hackathon Demo Script

1. **Tap the mic (or demo chip)** `"Aaj 500 rupees kaam mila"` → shows live pipeline **`₹500 → ₹8 invested → PMMY ₹50,000 eligible`** and speaks back in Hindi/Tamil/Telugu/English.
2. **Switch languages** (हिंदी / தமிழ் / తెలుగు / EN) in the top bar.
3. **Open Loans & Compare** → show `₹10,000 @ 48% vs 8%` = **`₹4,000 saved`**, press **Speak Savings**.
4. **Open Score & Income** → show Financial Health Score gauge (~78) & toggle 7D/30D earnings trend.
5. **Open Goals & Family** → show `Cycle kharidni hai`, `Beti ki padhai`, and **Jai Shakti SHG** combined pool.
6. **Click `Emergency` (or say `"Paise ki zarurat hai"`)** → switch to **Kavita Bai (`< ₹100`)** to trigger the live red alert + EMI calculator!
7. **Click `Test 2-Day Gap`** on Home → demonstrates the 2-day Voice Reminder banner & spoken prompt.

## Run Tests

```bash
python test_backend.py
```

## Project Structure

- `app.py` — FastAPI + SQLite REST backend & static file server
- `nlp_parser.py` — Multilingual voice intent & amount parser (HI/TA/TE/EN + Hinglish/Tanglish/Tenglish)
- `finance_engine.py` — Pure calculation engine for all scoring, investments, loans, EMIs, and goals
- `static/index.html` — Responsive accessible UI
- `static/styles.css` — Mobile-first rural-fintech theme
- `static/i18n.js` — Localized UI & voice output scripts (HI/TA/TE/EN)
- `static/app.js` — Web Speech API, Canvas charts, API wiring
- `test_backend.py` — Verification suite
- `start.bat` — One-click Windows launcher
