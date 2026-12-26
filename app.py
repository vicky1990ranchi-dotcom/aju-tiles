"""Tiles sales portal: orders, dispatch, pending, quotation.
Run:  pip install streamlit pandas
      streamlit run app.py
"""
import os
import sqlite3
from datetime import date

import pandas as pd
import streamlit as st

APP_NAME = "AJU Tiles"  # yahan apna naam likhein

st.set_page_config(page_title=APP_NAME, layout="wide")
BACKGROUND = "#EAF2FF"  # halka neela; rang yahan badlein
st.markdown(f"""<style>
.stApp, [data-testid="stHeader"] {{background-color: {BACKGROUND};}}
.stApp h1, .stApp h2, .stApp h3, .stApp [data-testid="stWidgetLabel"] p,
.stApp [data-testid="stRadio"] p, .stApp [data-testid="stMetric"] * {{color: #111827;}}
</style>""", unsafe_allow_html=True)
if os.path.exists("logo.png"):
    st.logo("logo.png", size="large")
st.title(APP_NAME)


def db():
    c = sqlite3.connect("portal.db")
    c.execute("PRAGMA foreign_keys = ON")
    c.executescript("""
    CREATE TABLE IF NOT EXISTS orders(
        di INTEGER PRIMARY KEY AUTOINCREMENT, order_date TEXT, client TEXT NOT NULL,
        client_type TEXT, phone TEXT, gstin TEXT, address TEXT, salesperson TEXT);
    CREATE TABLE IF NOT EXISTS lines(
        id INTEGER PRIMARY KEY AUTOINCREMENT, di INTEGER REFERENCES orders(di),
        product TEXT, color TEXT, unit TEXT, qty REAL, rate REAL, sale TEXT);
    CREATE TABLE IF NOT EXISTS dispatch(
        id INTEGER PRIMARY KEY AUTOINCREMENT, line_id INTEGER REFERENCES lines(id),
        dt TEXT, challan TEXT, qty REAL);
    """)
    return c


con = db()


def pipeline():
    df = pd.read_sql("""
        SELECT l.id AS line_id, o.di, o.order_date, o.client, l.product, l.color,
               l.unit, l.qty, l.rate, l.sale,
               COALESCE((SELECT SUM(qty) FROM dispatch d WHERE d.line_id = l.id), 0) AS dispatched
        FROM lines l JOIN orders o ON o.di = l.di ORDER BY o.di DESC""", con)
    df["pending"] = df.qty - df.dispatched
    gst = df.sale.map({"Sale A": 1.18, "Sale B": 1.0})
    df["total"] = (df.qty * df.rate * gst).round(2)
    return df


def new_order():
    st.header("New Order")
    a, b, c = st.columns(3)
    client = a.text_input("Client name *")
    ctype = b.selectbox("Client type *", ["Retail", "Dealer", "Contractor", "Government"])
    odate = c.date_input("Order date", date.today())
    phone = a.text_input("Phone")
    gstin = b.text_input("GSTIN")
    person = c.text_input("Sales person")
    address = st.text_area("Site address")

    st.subheader("Product lines")
    blank = pd.DataFrame([{"product": "", "color": "", "unit": "Sqmt",
                           "qty": 0.0, "rate": 0.0, "sale": "Sale A"}])
    lines = st.data_editor(
        blank, num_rows="dynamic", width="stretch",
        key=f"lines{st.session_state.get('form_no', 0)}",
        column_config={
            "unit": st.column_config.SelectboxColumn(options=["Sqmt", "Sqft", "Nos"], required=True),
            "sale": st.column_config.SelectboxColumn(options=["Sale A", "Sale B"], required=True),
            "qty": st.column_config.NumberColumn(min_value=0.0),
            "rate": st.column_config.NumberColumn("rate (without GST)", min_value=0.0),
        })
    good = lines.fillna({"product": "", "color": "", "qty": 0, "rate": 0, "unit": "Sqmt", "sale": "Sale A"})
    good = good[(good["product"].str.strip() != "") & (good.qty > 0)]
    base = good.qty * good.rate
    gst = (base[good.sale == "Sale A"] * 0.18).sum()
    st.metric("Total (Sale A par 18% GST)", f"₹{base.sum() + gst:,.2f}")

    if st.button("Save order", type="primary"):
        if not client.strip() or good.empty:
            st.error("Client name aur kam se kam ek product (qty ke saath) zaroori hai.")
            return
        with con:
            di = con.execute(
                "INSERT INTO orders(order_date,client,client_type,phone,gstin,address,salesperson)"
                " VALUES(?,?,?,?,?,?,?)",
                (str(odate), client.strip(), ctype, phone, gstin, address, person)).lastrowid
            for r in good.itertuples():
                con.execute("INSERT INTO lines(di,product,color,unit,qty,rate,sale) VALUES(?,?,?,?,?,?,?)",
                            (di, r.product.strip(), r.color, r.unit, float(r.qty), float(r.rate), r.sale))
        st.session_state.form_no = st.session_state.get("form_no", 0) + 1
        st.success(f"DI {di} save ho gaya.")


def dispatch_entry():
    st.header("Dispatch Entry")
    if "msg" in st.session_state:
        st.success(st.session_state.pop("msg"))
    df = pipeline()
    open_lines = df[df.pending > 0]
    if open_lines.empty:
        st.info("Koi pending order nahi hai.")
        return
    labels = {r.line_id: f"DI {r.di} | {r.client} | {r.product} {r.color} | pending {r.pending:g} {r.unit}"
              for r in open_lines.itertuples()}
    line = st.selectbox("Order line", list(labels), format_func=labels.get)
    pending = float(open_lines.set_index("line_id").pending[line])
    challan = st.text_input("Challan no. *")
    dt = st.date_input("Dispatch date", date.today())
    qty = st.number_input("Qty", min_value=0.0, max_value=pending, key=f"q{line}")
    if st.button("Save dispatch", type="primary"):
        if qty <= 0 or not challan.strip():
            st.error("Qty aur challan number dono bharein.")
            return
        with con:
            con.execute("INSERT INTO dispatch(line_id,dt,challan,qty) VALUES(?,?,?,?)",
                        (int(line), str(dt), challan.strip(), qty))
        st.session_state.msg = "Dispatch save ho gaya."
        st.rerun()


def order_list():
    st.header("Order Pipeline")
    df = pipeline()
    if df.empty:
        st.info("Abhi koi order nahi hai. New Order se shuru karein.")
        return
    search = st.text_input("Search (client, product ya DI)")
    if search:
        text = df.di.astype(str) + " " + df.client + " " + df["product"]
        df = df[text.str.contains(search, case=False, regex=False)]
    for tab, sale in zip(st.tabs(["Sale A", "Sale B"]), ["Sale A", "Sale B"]):
        part = df[df.sale == sale].drop(columns=["line_id", "sale"])
        tab.dataframe(part, hide_index=True, width="stretch")
        tab.download_button(f"{sale} CSV download", part.to_csv(index=False), f"{sale}.csv")


def quotation():
    st.header("Quotation")
    df = pipeline()
    if df.empty:
        st.info("Pehle order banayen.")
        return
    di = st.selectbox("DI select karein", sorted(df.di.unique(), reverse=True))
    q = df[df.di == di]
    text = [f"QUOTATION - DI {di}", f"Date: {date.today():%d-%m-%Y}", f"Client: {q.client.iloc[0]}", ""]
    for r in q.itertuples():
        tax = "incl. 18% GST" if r.sale == "Sale A" else "no GST"
        text.append(f"{r.product} {r.color}: {r.qty:g} {r.unit} x Rs {r.rate:,.2f} = Rs {r.total:,.2f} ({tax})")
    text += ["", f"TOTAL: Rs {q.total.sum():,.2f}"]
    body = "\n".join(text)
    st.code(body, language=None)
    st.download_button("Download", body, f"quotation_DI{di}.txt")


pages = {"Sales Orders": new_order, "Dispatch Entry": dispatch_entry,
         "Order Pipeline": order_list, "Quotation": quotation}
page_area = st.container()  # page upar dikhega
st.divider()
choice = st.radio("Navigate", list(pages), horizontal=True)  # menu neeche
with page_area:
    pages[choice]()
