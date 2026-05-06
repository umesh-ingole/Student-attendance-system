import streamlit as st
import pandas as pd
import numpy as np
from PIL import Image
import json
import os
from datetime import datetime

# -----------------------------
# CONFIG
# -----------------------------
st.set_page_config(page_title="Attendance System", layout="centered")

DATA_FILE = "data/data.json"

# -----------------------------
# LOAD / SAVE DATA
# -----------------------------
def load_data():
    if not os.path.exists(DATA_FILE):
        return {}
    with open(DATA_FILE, "r") as f:
        return json.load(f)

def save_data(data):
    os.makedirs("data", exist_ok=True)
    with open(DATA_FILE, "w") as f:
        json.dump(data, f, indent=4)

# -----------------------------
# UI TITLE
# -----------------------------
st.title("📸 Student Attendance System")
st.write("AI-based attendance using image upload (Cloud Compatible)")

data = load_data()

# -----------------------------
# SIDEBAR MENU
# -----------------------------
menu = st.sidebar.selectbox(
    "Menu",
    ["Register Student", "Mark Attendance", "View Attendance"]
)

# -----------------------------
# REGISTER STUDENT
# -----------------------------
if menu == "Register Student":
    st.header("🧑 Register New Student")

    name = st.text_input("Enter Student Name")
    student_id = st.text_input("Enter Student ID")

    uploaded_file = st.file_uploader("Upload Student Image", type=["jpg", "png"])

    if st.button("Register"):
        if name and student_id and uploaded_file:
            image = Image.open(uploaded_file)

            # Save image
            img_path = f"data/{student_id}.png"
            os.makedirs("data", exist_ok=True)
            image.save(img_path)

            data[student_id] = {
                "name": name,
                "image": img_path,
                "attendance": []
            }

            save_data(data)
            st.success(f"✅ {name} registered successfully!")

        else:
            st.error("❌ Please fill all fields")

# -----------------------------
# MARK ATTENDANCE
# -----------------------------
elif menu == "Mark Attendance":
    st.header("📷 Mark Attendance")

    uploaded_file = st.file_uploader("Upload Image", type=["jpg", "png"])

    if uploaded_file:
        image = Image.open(uploaded_file)
        st.image(image, caption="Uploaded Image", use_column_width=True)

        # SIMULATION (Replace with AI later)
        student_id = st.text_input("Enter Student ID manually (for now)")

        if st.button("Mark Attendance"):
            if student_id in data:
                now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                data[student_id]["attendance"].append(now)
                save_data(data)

                st.success(f"✅ Attendance marked for {data[student_id]['name']}")
            else:
                st.error("❌ Student not found")

# -----------------------------
# VIEW ATTENDANCE
# -----------------------------
elif menu == "View Attendance":
    st.header("📊 Attendance Records")

    if not data:
        st.warning("No data available")
    else:
        records = []

        for student_id, info in data.items():
            for entry in info["attendance"]:
                records.append({
                    "Student ID": student_id,
                    "Name": info["name"],
                    "Date & Time": entry
                })

        if records:
            df = pd.DataFrame(records)
            st.dataframe(df)
        else:
            st.info("No attendance marked yet")

# -----------------------------
# FOOTER
# -----------------------------
st.sidebar.info("Developed for Smart Attendance System Project")